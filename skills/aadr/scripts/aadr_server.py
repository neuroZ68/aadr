"""The local AADR review page: a small HTTP server on 127.0.0.1.

The page shows the rendered document with its findings, lets the reader
select text and comment, and queues comments for the agent ("Send to
agent"). The agent picks them up with `aadr.py wait`. The server only binds
to the loopback address, checks the Host and Origin headers, and requires a
per-session token on every API call, so other web pages cannot read the
document or plant comments.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import signal
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import aadr_core as core
import aadr_md

MAX_BODY = 1024 * 1024
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com data:; img-src 'self' data: https:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class ReviewServer(ThreadingHTTPServer):
    daemon_threads = True
    # Reuse a port left in TIME_WAIT by a page that just stopped. Not on Windows, where SO_REUSEADDR
    # would let a second process bind a port that is still in use.
    allow_reuse_address = os.name != "nt"

    def __init__(self, addr, review: core.Review, token: str):
        self.review = review
        self.token = token
        self._doc_cache = (None, None)
        self._cache_lock = threading.Lock()
        super().__init__(addr, Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]

    def doc_payload(self):
        st = self.review.doc.stat()
        key = (st.st_mtime_ns, st.st_size)
        with self._cache_lock:
            if self._doc_cache[0] != key:
                src = self.review.source()
                r = self.review.render_doc("local")
                h = hashlib.sha1(src.encode("utf-8", "replace")).hexdigest()[:16]
                self._doc_cache = (key, {"title": r.title, "html": r.html, "hash": h,
                                         "headings": [{"level": a, "text": b, "id": c} for a, b, c in r.headings]})
            return self._doc_cache[1]

    def version(self) -> str:
        parts = []
        rv = self.review
        for p in (rv.doc, rv.findings_path, rv.comments_path, rv.state_path, rv.config_path):
            try:
                s = p.stat()
                parts.append(f"{s.st_mtime_ns}:{s.st_size}")
            except FileNotFoundError:
                parts.append("-")
        return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


class Handler(BaseHTTPRequestHandler):
    server: ReviewServer
    server_version = "aadr"
    sys_version = ""

    def log_message(self, fmt, *args):
        if os.environ.get("AADR_VERBOSE"):
            sys.stderr.write("aadr: " + (fmt % args) + "\n")

    # -- guards
    def _allowed_hosts(self):
        p = self.server.port
        return {f"127.0.0.1:{p}", f"localhost:{p}", f"[::1]:{p}"}

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") in self._allowed_hosts()

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        return origin in {"http://" + h for h in self._allowed_hosts()}

    def _token_ok(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-AADR-Token", ""), self.server.token)

    # -- responses
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _err(self, code: int, msg: str):
        self._json(code, {"error": msg})

    # -- GET
    def do_GET(self):
        if not self._host_ok():
            return self._err(421, "wrong host")
        url = urllib.parse.urlsplit(self.path)
        path = url.path
        if path in ("/", "/index.html"):
            html = self.server.review.page("local", token=self.server.token)
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8",
                              {"Content-Security-Policy": CSP})
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        if path.startswith("/files/"):
            return self._file(urllib.parse.unquote(path[len("/files/"):]))
        if path == "/api/state":
            if not self._token_ok():
                return self._err(403, "missing or wrong token")
            q = urllib.parse.parse_qs(url.query)
            v = self.server.version()
            if q.get("v", [""])[0] == v:
                return self._json(200, {"unchanged": True, "v": v})
            return self._json(200, self._state(v, q.get("doc", [""])[0]))
        return self._err(404, "not found")

    do_HEAD = do_GET

    def _state(self, v: str, client_doc_hash: str):
        rv = self.server.review
        doc = self.server.doc_payload()
        st = rv.state()
        out = {
            "v": v,
            "document": {"file": rv.doc.name, "title": doc["title"], "hash": doc["hash"], "headings": doc["headings"]},
            "findings": rv.findings()["findings"],
            "comments": rv.comments()["comments"],
            "lenses": [{k: l[k] for k in ("id", "prefix", "name", "short", "on", "custom")} for l in rv.lenses()],
            "counts": rv.counts(),
            "round": st.get("round", 0),
        }
        if client_doc_hash != doc["hash"]:
            out["document"]["html"] = doc["html"]
        return out

    def _file(self, rel: str):
        base = self.server.review.doc.parent.resolve()
        try:
            real = (base / rel).resolve(strict=True)
        except (FileNotFoundError, OSError, RuntimeError):
            return self._err(404, "not found")
        if base not in real.parents or not real.is_file() or ".aadr" in real.relative_to(base).parts:
            return self._err(404, "not found")
        if real.suffix.lower() not in core.IMAGE_TYPES or real.stat().st_size > core.MAX_IMAGE:
            return self._err(404, "not found")
        extra = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"}
        return self._send(200, real.read_bytes(), core.guess_type(real), extra)

    # -- POST
    def do_POST(self):
        if not self._host_ok():
            return self._err(421, "wrong host")
        if not self._origin_ok():
            return self._err(403, "wrong origin")
        if not self._token_ok():
            return self._err(403, "missing or wrong token")
        ctype = self.headers.get("Content-Type", "")
        if not ctype.startswith("application/json"):
            return self._err(415, "send JSON")
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._err(400, "bad length")
        if n > MAX_BODY:
            return self._err(413, "too large")
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._err(400, "bad JSON")
        if not isinstance(body, dict):
            return self._err(400, "send a JSON object")
        try:
            result = self._route(urllib.parse.urlsplit(self.path).path, body)
        except core.AadrError as e:
            return self._err(400, str(e))
        return self._json(200, result if result is not None else {"ok": True})

    def _route(self, path: str, b: dict):
        rv = self.server.review
        s = lambda k, d="": str(b.get(k, d) or d)
        if path == "/api/comment":
            return rv.add_comment(s("text"), quote=s("quote"), section=s("section"),
                                  occurrence=b.get("occurrence", 1), send=bool(b.get("send")))
        if path == "/api/send-all":
            return {"sent": rv.send_all()}
        if path == "/api/scan":
            return rv.request_scan(s("note"))
        if path == "/api/grill":
            return rv.request_grill(s("note"))
        if path == "/api/lenses":
            on = [x for x in b.get("on", []) if isinstance(x, str)]
            off = [x for x in b.get("off", []) if isinstance(x, str)]
            rv.set_lenses(on, off)
            return {"ok": True}
        m = re.fullmatch(r"/api/comment/(c\d{1,6})/(send|reply|resolve|reopen|delete)", path)
        if m:
            cid, act = m.groups()
            if act == "send":
                return rv.send_comment(cid)
            if act == "reply":
                return rv.user_reply(cid, s("text"), send=b.get("send", True) is not False)
            if act == "resolve":
                return rv.resolve_comment(cid, by="user")
            if act == "reopen":
                return rv.reopen_comment(cid)
            rv.delete_comment(cid)
            return {"ok": True}
        m = re.fullmatch(r"/api/finding/([A-Z]{1,2}\d{1,5})/(fix|keep|reopen)", path)
        if m:
            fid, act = m.groups()
            if act == "fix":
                return rv.request_fix(fid, s("note"))
            if act == "keep":
                rv.set_findings([fid], "kept", s("note") or "Kept as written by the reviewer.", by="user")
                return {"ok": True}
            rv.set_findings([fid], "open", "Reopened by the reviewer.", by="user")
            return {"ok": True}
        raise core.AadrError("unknown action")


def pick_port(preferred: int) -> int:
    import socket
    candidates = ([preferred + k for k in range(20)] if preferred else []) + [0]
    for p in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if ReviewServer.allow_reuse_address:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return s.getsockname()[1]
            except OSError:
                continue
    return 0


def make_server(review: core.Review, port: int = 0) -> ReviewServer:
    review.ensure()
    token = secrets.token_urlsafe(24)
    return ReviewServer(("127.0.0.1", pick_port(port) if port else 0), review, token)


def serve(review: core.Review, port: int = 8765, open_browser: bool = False) -> None:
    srv = make_server(review, port)
    url = f"http://127.0.0.1:{srv.port}/"
    core.write_json(review.server_path, {"pid": os.getpid(), "port": srv.port, "url": url,
                                         "started": core.now_iso(), "document": str(review.doc)})

    def stop(*_):
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    print(f"AADR review page: {url}", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        try:
            info = core.read_json(review.server_path, {})
            if info.get("pid") == os.getpid():
                review.server_path.unlink()
        except (FileNotFoundError, core.AadrError):
            pass
