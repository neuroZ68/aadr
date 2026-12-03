"""AADR review state: config, lenses, findings, comments, the review record,
page assembly, snapshots, and git commits. Standard library only.

Everything for one document lives beside it, in `.aadr/<stem>/`:

    .aadr/config.json            lens switches and options (shared by the folder)
    .aadr/<stem>/state.json      round counter, artifact link, events
    .aadr/<stem>/findings.json   numbered findings from the lenses
    .aadr/<stem>/comments.json   comments from the local review page
    .aadr/<stem>/record.md       the review record, one section per round
    .aadr/<stem>/build/          rendered pages (not committed)
    .aadr/<stem>/history/        a copy of the document before each round (not committed)
"""

from __future__ import annotations

import base64
import contextlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

import aadr_md

VERSION = "0.3.0"
HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"


class AadrError(Exception):
    pass


# ---------------------------------------------------------------- lenses

LENSES = [
    {
        "id": "gaps", "prefix": "G", "name": "Gaps", "default": True,
        "short": "Missing information a reader needs to act on or trust the text: unstated values, steps, owners, criteria, placeholders.",
    },
    {
        "id": "defensive", "prefix": "D", "name": "Defensive writing", "default": True,
        "short": "Pre-emptive apologies, stacked hedges, reflexive disclaimers, and self-weakening phrases that cost a claim its force.",
    },
    {
        "id": "vague", "prefix": "V", "name": "Vague points", "default": True,
        "short": "Statements with no number, example, or name where the reader needs one ('several', 'significant', 'recently', 'improves').",
    },
    {
        "id": "facts", "prefix": "F", "name": "Fact check", "default": True,
        "short": "Checkable claims (numbers, dates, names, quotations, citations) that are wrong, outdated, or could not be verified.",
    },
    {
        "id": "support", "prefix": "S", "name": "Unsupported claims", "default": True,
        "short": "Assertions with no evidence or citation, and claims stronger than their evidence (causal from correlational, 'proves', 'always').",
    },
    {
        "id": "consistency", "prefix": "C", "name": "Inconsistencies", "default": True,
        "short": "Places that disagree with each other: numbers, names, units, terms, or definitions that change across the document.",
    },
    {
        "id": "terms", "prefix": "T", "name": "Undefined terms", "default": True,
        "short": "Acronyms, jargon, and symbols used before they are defined, or beyond the intended reader.",
    },
    {
        "id": "logic", "prefix": "L", "name": "Logic and flow", "default": True,
        "short": "Conclusions that do not follow, missing steps in an argument, and paragraphs whose point is unclear.",
    },
    {
        "id": "references", "prefix": "R", "name": "Cross-references", "default": True,
        "short": "References to figures, tables, sections, steps, or sources that do not exist or point to the wrong place.",
    },
    {
        "id": "redundancy", "prefix": "P", "name": "Padding and repetition", "default": False,
        "short": "Repeated content, filler openers, and sentences that can go without losing anything.",
    },
    {
        "id": "structure", "prefix": "O", "name": "Organization", "default": False,
        "short": "Buried main points, content in the wrong section, and headings that do not match what follows.",
    },
    {
        "id": "actionability", "prefix": "A", "name": "Actionability", "default": False,
        "short": "Instructions a reader cannot carry out as written: missing who, what, how much, when, or what to do if it fails.",
    },
]

FINDING_STATUSES = ("open", "fixed", "kept", "withdrawn")
SEVERITIES = ("high", "medium", "low")
RESULTS = ("changed", "not-changed", "answered", "kept", "question")
COMMENT_KINDS = ("comment", "fix", "scan", "grill", "question")
ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
PREFIX_RE = re.compile(r"^[A-Z]{1,2}$")
NAME_RE = re.compile(r"^[^\W\d_][\w .,'’-]{1,79}$", re.U)
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml"}
MAX_IMAGE = 8 * 1024 * 1024
MAX_EMBED_TOTAL = 14 * 1024 * 1024


def safe_name(name: Optional[str]) -> str:
    if name and NAME_RE.match(name.strip()):
        return name.strip()
    return "a reviewer"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def one_line(s: str, limit: int = 300) -> str:
    s = re.sub(r"\s+", " ", s or "").strip().replace("|", "/")
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


_PUNCT = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
    "–": "-", "—": "-", "‒": "-", "―": "-", "−": "-",
    " ": " ", " ": " ", " ": " ", "​": "",
})


def norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "").translate(_PUNCT).replace("…", "...")
    return re.sub(r"\s+", " ", s).strip()


def loose(s: str) -> str:
    s = norm(s)
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"[*_`]", "", s)
    return re.sub(r"\s+", " ", s).strip().casefold()


# ---------------------------------------------------------------- files


_UMASK = os.umask(0)
os.umask(_UMASK)


def _publish(tmp: str, path: Path) -> None:
    with contextlib.suppress(OSError):
        os.chmod(tmp, 0o666 & ~_UMASK)
    os.replace(tmp, path)


def read_json(path: Path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as e:
        raise AadrError(f"{path} is not valid JSON ({e}); fix or remove it") from e


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        _publish(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    _publish(tmp, path)


@contextlib.contextmanager
def file_lock(path: Path, timeout: float = 10.0, stale: float = 30.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            with contextlib.suppress(FileNotFoundError):
                if time.time() - path.stat().st_mtime > stale:
                    path.unlink()
                    continue
            if time.monotonic() > deadline:
                raise AadrError(f"could not lock {path}; another AADR process is busy")
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            path.unlink()


# ---------------------------------------------------------------- the review


class Review:
    def __init__(self, doc_path: str | os.PathLike):
        p = Path(doc_path).expanduser()
        if not p.is_file():
            raise AadrError(f"no such document: {doc_path}")
        self.doc = p.resolve()
        if self.doc.suffix.lower() not in (".md", ".markdown", ".txt", ".mdx", ".qmd", ".rmd"):
            raise AadrError("AADR reviews Markdown or plain-text files (.md, .markdown, .txt, .qmd, .rmd)")
        stem = re.sub(r"[^A-Za-z0-9._-]", "-", self.doc.stem)[:80].strip(".") or "document"
        self.root = self.doc.parent / ".aadr"
        self.dir = self.root / stem
        self.stem = stem
        self.config_path = self.root / "config.json"
        self.state_path = self.dir / "state.json"
        self.findings_path = self.dir / "findings.json"
        self.comments_path = self.dir / "comments.json"
        self.record_path = self.dir / "record.md"
        self.build_dir = self.dir / "build"
        self.history_dir = self.dir / "history"
        self.server_path = self.dir / "server.json"
        self._lock_path = self.dir / ".lock"
        self._text_cache = (None, None)

    # -- setup
    def init(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        gi = self.root / ".gitignore"
        if not gi.exists():
            write_text(gi, "*/build/\n*/history/\n*/server.json\n*/server.log\n*/.lock\n.tmp-*\n*/.tmp-*\n")
        if not self.config_path.exists():
            write_json(self.config_path, default_config())
        with self.lock():
            if not self.state_path.exists():
                write_json(self.state_path, {"aadr": VERSION, "document": self.doc.name, "created": now_iso(),
                                             "round": 0, "last_record_ts": 0, "artifact": None, "events": []})
            if not self.findings_path.exists():
                write_json(self.findings_path, {"next": {}, "findings": []})
            if not self.comments_path.exists():
                write_json(self.comments_path, {"next": 1, "comments": []})

    def ensure(self) -> None:
        if not self.state_path.exists():
            self.init()

    def lock(self):
        return file_lock(self._lock_path)

    # -- config and lenses
    def config(self) -> dict:
        cfg = default_config()
        user = read_json(self.config_path, {})
        if isinstance(user, dict):
            for k, v in user.items():
                if k == "lenses" and isinstance(v, dict):
                    cfg["lenses"].update({str(a): bool(b) for a, b in v.items()})
                else:
                    cfg[k] = v
        return cfg

    def lenses(self) -> list[dict]:
        cfg = self.config()
        out = []
        seen_prefix = set()
        for l in LENSES:
            d = dict(l)
            d["on"] = bool(cfg["lenses"].get(l["id"], l["default"]))
            d["custom"] = False
            out.append(d)
            seen_prefix.add(l["prefix"])
        ids = {l["id"] for l in LENSES}
        for c in cfg.get("custom_lenses") or []:
            if not isinstance(c, dict):
                continue
            cid, pre = str(c.get("id", "")), str(c.get("prefix", ""))
            if not ID_RE.match(cid) or cid in ids or not PREFIX_RE.match(pre) or pre in seen_prefix:
                continue
            ids.add(cid)
            seen_prefix.add(pre)
            out.append({
                "id": cid, "prefix": pre, "name": str(c.get("name") or cid)[:60],
                "short": str(c.get("short") or c.get("instructions") or "")[:300],
                "instructions": str(c.get("instructions") or "")[:4000],
                "default": True, "on": bool(cfg["lenses"].get(cid, True)), "custom": True,
            })
        return out

    def lens_map(self) -> dict:
        return {l["id"]: l for l in self.lenses()}

    def set_names(self, reader: Optional[str] = None, agent: Optional[str] = None) -> None:
        """Display names for the review page: the reader's initials on their bubbles, and the agent's name."""
        with file_lock(self.root / ".config.lock"):
            user = read_json(self.config_path, default_config())
            for key, val in (("reader", reader), ("agent", agent)):
                if val is not None:
                    val = val.strip()
                    if val and not NAME_RE.match(val):
                        raise AadrError(f"{key} name must start with a letter and use only letters, digits, spaces, and . , ' -")
                    user[key] = val
            write_json(self.config_path, user)

    def set_lenses(self, on: Iterable[str] = (), off: Iterable[str] = ()) -> list[dict]:
        known = self.lens_map()
        bad = [x for x in list(on) + list(off) if x not in known]
        if bad:
            raise AadrError(f"unknown lens: {', '.join(bad)} (known: {', '.join(known)})")
        with file_lock(self.root / ".config.lock"):
            user = read_json(self.config_path, default_config())
            user.setdefault("lenses", {})
            for x in on:
                user["lenses"][x] = True
            for x in off:
                user["lenses"][x] = False
            write_json(self.config_path, user)
        return self.lenses()

    # -- document text
    def source(self) -> str:
        return self.doc.read_text(encoding="utf-8", errors="replace")

    def render_doc(self, mode: str = "artifact"):
        embedded = {"total": 0}
        base = self.doc.parent.resolve()

        def resolve(src: str):
            src = src.strip()
            if re.match(r"^https?://", src, re.I):
                return None if mode == "artifact" else src
            if re.match(r"^[a-z][a-z0-9+.-]*:", src, re.I) or src.startswith(("//", "\\")):
                return None
            rel = urllib.parse.unquote(src.split("#", 1)[0].split("?", 1)[0])
            target = (self.doc.parent / rel)
            try:
                real = target.resolve(strict=True)
            except (FileNotFoundError, OSError, RuntimeError):
                return None
            if base not in real.parents or not real.is_file():
                return None
            ext = real.suffix.lower()
            if ext not in IMAGE_TYPES or real.stat().st_size > MAX_IMAGE:
                return None
            if ".aadr" in real.relative_to(base).parts:
                return None
            if mode == "local":
                return "/files/" + urllib.parse.quote(real.relative_to(base).as_posix())
            data = real.read_bytes()
            if embedded["total"] + len(data) > MAX_EMBED_TOTAL:
                return None
            embedded["total"] += len(data)
            return f"data:{IMAGE_TYPES[ext]};base64,{base64.b64encode(data).decode()}"

        return aadr_md.render(self.source(), resolve_image=resolve, fallback_title=self.doc.stem)

    def plain_text(self) -> str:
        st = self.doc.stat()
        key = (st.st_mtime_ns, st.st_size)
        if self._text_cache[0] != key:
            r = self.render_doc("local")
            self._text_cache = (key, aadr_md.html_to_text(r.html))
        return self._text_cache[1]

    def locate(self, quote: str) -> int:
        """How many times a quote occurs in the rendered text (loose match if exact fails)."""
        if not quote:
            return 0
        text = self.plain_text()
        q = norm(quote)
        n = norm(text).count(q) if q else 0
        if n:
            return n
        lq = loose(quote)
        return loose(text).count(lq) if lq else 0

    # -- state
    def state(self) -> dict:
        self.ensure()
        return read_json(self.state_path, {})

    def update_state(self, **kw) -> dict:
        with self.lock():
            st = read_json(self.state_path, {})
            st.update(kw)
            write_json(self.state_path, st)
            return st

    # -- findings
    def findings(self) -> dict:
        self.ensure()
        return read_json(self.findings_path, {"next": {}, "findings": []})

    def add_findings(self, items: list[dict], by: str = "agent"):
        if not isinstance(items, list):
            raise AadrError("findings must be a JSON list of objects")
        lenses = self.lens_map()
        added, warnings = [], []
        with self.lock():
            data = read_json(self.findings_path, {"next": {}, "findings": []})
            st = read_json(self.state_path, {})
            existing = {(f["lens"], loose(f.get("quote", ""))) for f in data["findings"] if f["status"] == "open"}
            for k, it in enumerate(items, 1):
                if not isinstance(it, dict):
                    warnings.append(f"item {k}: not an object, skipped")
                    continue
                lens = str(it.get("lens", "")).strip()
                if lens not in lenses:
                    warnings.append(f"item {k}: unknown lens '{lens}', skipped")
                    continue
                if not lenses[lens]["on"]:
                    warnings.append(f"item {k}: lens '{lens}' is off, skipped")
                    continue
                note = str(it.get("note", "")).strip()
                if not note:
                    warnings.append(f"item {k}: a finding needs a note, skipped")
                    continue
                quote = str(it.get("quote", "") or "").strip()
                if (lens, loose(quote)) in existing and quote:
                    warnings.append(f"item {k}: an open {lens} finding already covers that text, skipped")
                    continue
                pre = lenses[lens]["prefix"]
                num = int(data["next"].get(pre, 1))
                fid = f"{pre}{num}"
                data["next"][pre] = num + 1
                sev = str(it.get("severity", "medium")).lower()
                f = {
                    "id": fid, "lens": lens, "status": "open",
                    "quote": quote[:600], "occurrence": _pos_int(it.get("occurrence"), 1),
                    "section": str(it.get("section", "") or "")[:200],
                    "note": note[:2000],
                    "suggestion": str(it.get("suggestion", "") or "")[:4000],
                    "for": str(it.get("for", "") or "")[:120],
                    "severity": sev if sev in SEVERITIES else "medium",
                    "sources": [str(s)[:500] for s in (it.get("sources") or []) if s][:10],
                    "verdict": str(it.get("verdict", "") or "")[:40],
                    "round": int(st.get("round", 0)) + 1,
                    "created": now_iso(), "created_ts": time.time(), "ts": time.time(), "by": by,
                    "log": [],
                }
                if quote:
                    hits = self.locate(quote)
                    if hits == 0:
                        warnings.append(f"{fid}: quote not found in the rendered text; it will be listed without a highlight")
                    elif hits > 1 and "occurrence" not in it:
                        warnings.append(f"{fid}: quote occurs {hits} times; the first is highlighted (set occurrence to pick another)")
                data["findings"].append(f)
                existing.add((lens, loose(quote)))
                added.append(fid)
            write_json(self.findings_path, data)
        return added, warnings

    def set_findings(self, ids: list[str], status: str, resolution: str = "", by: str = "agent") -> list[str]:
        if status not in FINDING_STATUSES:
            raise AadrError(f"status must be one of {', '.join(FINDING_STATUSES)}")
        changed = []
        with self.lock():
            data = read_json(self.findings_path, {"next": {}, "findings": []})
            index = {f["id"]: f for f in data["findings"]}
            missing = [i for i in ids if i not in index]
            if missing:
                raise AadrError(f"no such finding: {', '.join(missing)}")
            for i in ids:
                f = index[i]
                if f["status"] == status and not resolution:
                    continue
                f["status"] = status
                f["resolution"] = resolution[:1000]
                f["ts"] = time.time()
                f["log"].append({"at": now_iso(), "status": status, "by": by, "note": resolution[:1000]})
                changed.append(i)
            write_json(self.findings_path, data)
            if by == "user" and changed:
                st = read_json(self.state_path, {})
                st.setdefault("events", []).extend(
                    {"type": f"finding-{status}", "finding": i, "at": now_iso(), "delivered": False} for i in changed
                )
                write_json(self.state_path, st)
        return changed

    def update_finding(self, fid: str, **fields) -> dict:
        allowed = {"note", "suggestion", "quote", "section", "severity", "for", "occurrence", "sources", "verdict"}
        with self.lock():
            data = read_json(self.findings_path, {"next": {}, "findings": []})
            f = next((x for x in data["findings"] if x["id"] == fid), None)
            if not f:
                raise AadrError(f"no such finding: {fid}")
            for k, v in fields.items():
                if k in allowed and v is not None:
                    f[k] = v
            f["ts"] = time.time()
            write_json(self.findings_path, data)
            return f

    # -- comments
    def comments(self) -> dict:
        self.ensure()
        return read_json(self.comments_path, {"next": 1, "comments": []})

    def add_comment(self, text: str, quote: str = "", section: str = "", finding: str = "",
                    kind: str = "comment", send: bool = False, occurrence: int = 1, by: str = "user") -> dict:
        text = (text or "").strip()
        if kind not in COMMENT_KINDS:
            raise AadrError(f"kind must be one of {', '.join(COMMENT_KINDS)}")
        if not text and kind == "comment":
            raise AadrError("a comment needs text")
        with self.lock():
            data = read_json(self.comments_path, {"next": 1, "comments": []})
            cid = f"c{data['next']}"
            data["next"] += 1
            c = {
                "id": cid, "kind": kind, "status": "sent" if send else "draft",
                "quote": (quote or "")[:2000], "occurrence": _pos_int(occurrence, 1),
                "section": (section or "")[:200], "finding": (finding or "")[:20],
                "created": now_iso(), "ts": time.time(), "by": by,
                "thread": [{"by": by, "text": text[:8000], "at": now_iso(), "ts": time.time()}],
            }
            data["comments"].append(c)
            write_json(self.comments_path, data)
            return c

    def _edit_comment(self, cid: str, fn):
        with self.lock():
            data = read_json(self.comments_path, {"next": 1, "comments": []})
            c = next((x for x in data["comments"] if x["id"] == cid), None)
            if not c:
                raise AadrError(f"no such comment: {cid}")
            out = fn(c, data)
            write_json(self.comments_path, data)
            return out if out is not None else c

    def send_comment(self, cid: str) -> dict:
        def fn(c, _):
            if c["status"] == "draft":
                c["status"] = "sent"
                c["ts"] = time.time()
        return self._edit_comment(cid, fn)

    def send_all(self) -> int:
        with self.lock():
            data = read_json(self.comments_path, {"next": 1, "comments": []})
            n = 0
            for c in data["comments"]:
                if c["status"] == "draft":
                    c["status"] = "sent"
                    c["ts"] = time.time()
                    n += 1
            write_json(self.comments_path, data)
            return n

    def user_reply(self, cid: str, text: str, send: bool = True) -> dict:
        """The reader replies. send=False holds the reply as a draft (grill answers wait for the whole round)."""
        text = (text or "").strip()
        if not text:
            raise AadrError("a reply needs text")

        def fn(c, _):
            c["thread"].append({"by": "user", "text": text[:8000], "at": now_iso(), "ts": time.time()})
            c["status"] = "sent" if send else "draft"
            c["ts"] = time.time()
        return self._edit_comment(cid, fn)

    def agent_reply(self, cid: str, text: str, result: str = "answered", commit: str = "",
                    resolve: bool = False) -> dict:
        text = (text or "").strip()
        if not text:
            raise AadrError("a reply needs text")
        if result not in RESULTS:
            raise AadrError(f"result must be one of {', '.join(RESULTS)}")
        if commit and not re.fullmatch(r"[0-9a-f]{7,40}", commit):
            raise AadrError("commit must be a short or full git hash")

        def fn(c, _):
            c["thread"].append({"by": "agent", "text": text[:8000], "at": now_iso(), "ts": time.time(),
                                "result": result, "commit": commit[:12]})
            c["status"] = "resolved" if (resolve and result != "question") else "answered"
            c["ts"] = time.time()
        return self._edit_comment(cid, fn)

    def resolve_comment(self, cid: str, by: str = "user") -> dict:
        def fn(c, _):
            c["status"] = "resolved"
            c["resolved_by"] = by
            c["ts"] = time.time()
        return self._edit_comment(cid, fn)

    def reopen_comment(self, cid: str) -> dict:
        def fn(c, _):
            if c["status"] == "resolved":
                c["status"] = "answered"
                c["ts"] = time.time()
        return self._edit_comment(cid, fn)

    def delete_comment(self, cid: str) -> None:
        with self.lock():
            data = read_json(self.comments_path, {"next": 1, "comments": []})
            c = next((x for x in data["comments"] if x["id"] == cid), None)
            if not c:
                raise AadrError(f"no such comment: {cid}")
            if c["status"] != "draft" or c["kind"] == "question":
                raise AadrError("only a draft comment can be deleted")
            data["comments"] = [x for x in data["comments"] if x["id"] != cid]
            write_json(self.comments_path, data)

    def request_fix(self, fid: str, note: str = "") -> dict:
        f = next((x for x in self.findings()["findings"] if x["id"] == fid), None)
        if not f:
            raise AadrError(f"no such finding: {fid}")
        text = f"Fix {fid}." + (f" {note.strip()}" if note and note.strip() else "")
        return self.add_comment(text, quote=f.get("quote", ""), section=f.get("section", ""), finding=fid,
                                kind="fix", send=True, occurrence=f.get("occurrence", 1))

    def request_scan(self, note: str = "") -> dict:
        on = [l["id"] for l in self.lenses() if l["on"]]
        text = "Review the document again with the lenses that are on: " + ", ".join(on) + "."
        if note and note.strip():
            text += " " + note.strip()
        return self.add_comment(text, kind="scan", send=True)

    def request_grill(self, note: str = "") -> dict:
        text = "Grill me about this document."
        if note and note.strip():
            text += " " + note.strip()
        return self.add_comment(text, kind="grill", send=True)

    def ask(self, items: list) -> tuple:
        """Grill mode: post one round of the agent's questions, each a thread the reader answers.

        Each item: question (required), recommend (required), title, quote, section, occurrence.
        Returns (round, ids, warnings).
        """
        found = {}
        for it in items:
            q = str(it.get("quote") or "") if isinstance(it, dict) else ""
            if q and q not in found:
                found[q] = self.locate(q)
        added, warnings = [], []
        with self.lock():
            data = read_json(self.comments_path, {"next": 1, "comments": []})
            rnd = 1 + max((int(c.get("grill_round", 0)) for c in data["comments"]), default=0)
            for i, it in enumerate(items, 1):
                if not isinstance(it, dict):
                    warnings.append(f"item {i}: not an object, skipped")
                    continue
                title = one_line(str(it.get("title") or ""), 120)
                body = str(it.get("question") or it.get("text") or "").strip()
                rec = str(it.get("recommend") or "").strip()
                label = title or body[:40]
                if not body:
                    warnings.append(f"item {i}: needs a question, skipped")
                    continue
                if not rec:
                    warnings.append(f"item {i} ({label}): needs a recommended answer, skipped")
                    continue
                quote = str(it.get("quote") or "")
                if quote and not found.get(quote):
                    warnings.append(f"item {i} ({label}): quote not found in the document; the question is kept beside its section")
                now = time.time()
                cid = f"c{data['next']}"
                data["next"] += 1
                data["comments"].append({
                    "id": cid, "kind": "question", "status": "answered",
                    "quote": quote[:2000] if found.get(quote) else "", "occurrence": _pos_int(it.get("occurrence", 1), 1),
                    "section": str(it.get("section") or "")[:200], "finding": str(it.get("finding") or "")[:20],
                    "created": now_iso(), "ts": now, "by": "agent", "grill_round": rnd, "q": len(added) + 1,
                    "thread": [{"by": "agent", "title": title, "text": body[:8000], "recommend": rec[:2000],
                                "at": now_iso(), "ts": now}],
                })
                added.append(cid)
            write_json(self.comments_path, data)
        return rnd, added, warnings

    def pending(self, mark_delivered: bool = True) -> dict:
        comments = [c for c in self.comments()["comments"] if c["status"] == "sent"]
        with self.lock():
            st = read_json(self.state_path, {})
            events = [{k: v for k, v in e.items() if k != "delivered"}
                      for e in st.get("events", []) if not e.get("delivered")]
            if mark_delivered and events:
                for e in st.get("events", []):
                    e["delivered"] = True
                st["events"] = st["events"][-200:]
                write_json(self.state_path, st)
        fmap = {f["id"]: f for f in self.findings()["findings"]}
        out = []
        for c in sorted(comments, key=lambda c: c["created"]):
            item = {k: c[k] for k in ("id", "kind", "quote", "occurrence", "section", "finding")}
            if c["kind"] == "question":
                item["grill_round"], item["q"] = c.get("grill_round"), c.get("q")
            item["thread"] = [{k: m[k] for k in ("by", "title", "text", "recommend") if m.get(k)} for m in c["thread"]]
            if c.get("finding") in fmap:
                f = fmap[c["finding"]]
                item["finding_detail"] = {k: f.get(k) for k in ("id", "lens", "note", "suggestion", "status")}
            out.append(item)
        return {"document": str(self.doc), "pending": out, "events": events,
                "lenses_on": [l["id"] for l in self.lenses() if l["on"]],
                "open_findings": sum(1 for f in fmap.values() if f["status"] == "open")}

    def wait(self, timeout: float = 600, settle: float = 2.0, interval: float = 0.75) -> dict:
        self.ensure()
        deadline = time.monotonic() + timeout
        last_sig, stable_since = None, None
        while True:
            sent = [c for c in self.comments()["comments"] if c["status"] == "sent"]
            if sent:
                sig = tuple((c["id"], c["ts"]) for c in sent)
                if sig != last_sig:
                    last_sig, stable_since = sig, time.monotonic()
                if time.monotonic() - stable_since >= settle:
                    return self.pending()
            if time.monotonic() > deadline:
                return {"document": str(self.doc), "pending": [], "events": [], "timeout": True}
            time.sleep(interval)

    # -- counts and summary
    def counts(self) -> dict:
        fs = self.findings()["findings"]
        lens = {}
        for f in fs:
            d = lens.setdefault(f["lens"], {"open": 0, "fixed": 0, "kept": 0, "withdrawn": 0})
            d[f["status"]] = d.get(f["status"], 0) + 1
        cs = self.comments()["comments"]
        return {
            "open": sum(1 for f in fs if f["status"] == "open"),
            "fixed": sum(1 for f in fs if f["status"] == "fixed"),
            "kept": sum(1 for f in fs if f["status"] == "kept"),
            "withdrawn": sum(1 for f in fs if f["status"] == "withdrawn"),
            "by_lens": lens,
            "comments": {s: sum(1 for c in cs if c["status"] == s) for s in ("draft", "sent", "answered", "resolved")},
        }

    def open_summary(self) -> str:
        lm = self.lens_map()
        c = self.counts()
        parts = [f"{lm[k]['prefix'] if k in lm else k} {v['open']}" for k, v in c["by_lens"].items() if v.get("open")]
        sep = " · "
        return f"{c['open']} open" + (" (" + sep.join(parts) + ")" if parts else "")

    # -- the review record
    def record(self, by: str = "", extra_rows: Optional[list] = None, note: str = "") -> str:
        """Append one round to record.md from what changed since the last record."""
        by = safe_name(by or git_user_name(self.doc.parent))
        lm = self.lens_map()
        with self.lock():
            st = read_json(self.state_path, {})
            since = float(st.get("last_record_ts", 0))
            rows = []
            fmap = {f["id"]: f for f in self.findings()["findings"]}
            covered = set()
            for c in self.comments()["comments"]:
                if c["kind"] == "question":
                    answers = [m for m in c["thread"] if m["by"] != "agent" and m.get("ts", 0) > since]
                    if answers:
                        ask = c["thread"][0]
                        said = answers[-1]["text"]
                        yes = re.fullmatch(r"(?i)\s*(yes|y|agreed|ok|okay|sure|go with (that|it|your recommendation))\W*", said)
                        rows.append((f"Question {c.get('grill_round', '?')}.{c.get('q', '?')}: {ask.get('title') or ask['text']}",
                                     c.get("section", ""),
                                     f"Decided: {ask.get('recommend', '')} (accepted)" if yes else f"Decided: {said}"))
                    continue
                agent = [m for m in c["thread"] if m["by"] == "agent" and m.get("ts", 0) > since]
                if not agent:
                    continue
                m = agent[-1]
                first = next((x["text"] for x in c["thread"] if x["by"] != "agent"), "")
                if c["kind"] == "fix" and c.get("finding") in fmap:
                    f = fmap[c["finding"]]
                    covered.add(f["id"])
                    item = f"Fix {f['id']} ({lm.get(f['lens'], {}).get('name', f['lens'])}): {f['note']}"
                else:
                    item = ("Re-review request: " if c["kind"] == "scan" else "Comment: ") + first
                commit = f" (commit {m['commit']})" if m.get("commit") else ""
                rows.append((item, c.get("section") or c.get("finding") or "",
                             f"{_result_word(m.get('result'))}: {m['text']}{commit}"))
            for f in fmap.values():
                if f["status"] == "open" or float(f.get("ts", 0)) <= since or not f.get("log") or f["id"] in covered:
                    continue
                last = f["log"][-1]
                name = lm.get(f["lens"], {}).get("name", f["lens"])
                who = " (by the reviewer)" if last.get("by") == "user" else ""
                rows.append((f"{f['id']} {name}: {f['note']}", f.get("section", ""),
                             f"{f['status'].capitalize()}{who}: {last.get('note') or '-'}"))
            for r in extra_rows or []:
                if isinstance(r, dict):
                    rows.append((str(r.get("item", "")), str(r.get("where", "")), str(r.get("result", ""))))
            new_ids = [f["id"] for f in self.findings()["findings"] if float(f.get("created_ts", 0)) > since]
            if not rows and not note and not new_ids:
                return ""
            rnd = int(st.get("round", 0)) + 1
            stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
            lines = [f"## Round {rnd} · {stamp} · {by}", ""]
            if note:
                lines += [one_line(note, 600), ""]
            if new_ids:
                lines += [f"New findings: {', '.join(new_ids)}.", ""]
            if rows:
                lines += ["| # | Item | Where | Result |", "| --- | --- | --- | --- |"]
                for k, (a, b, c) in enumerate(rows, 1):
                    lines.append(f"| {k} | {one_line(a)} | {one_line(b, 80)} | {one_line(c)} |")
                lines.append("")
            lines += [f"Open findings after this round: {self.open_summary()}.", ""]
            text = self.record_path.read_text(encoding="utf-8") if self.record_path.exists() else (
                f"# AADR record: {self.doc.name}\n\n"
                "One section per round. Earlier rounds are never rewritten.\n\n")
            if not text.endswith("\n"):
                text += "\n"
            write_text(self.record_path, text + "\n".join(lines))
            st["round"] = rnd
            st["last_record_ts"] = time.time()
            write_json(self.state_path, st)
        return "\n".join(lines)

    # -- snapshots and git
    def snapshot(self) -> Path:
        self.history_dir.mkdir(parents=True, exist_ok=True)
        rnd = int(self.state().get("round", 0)) + 1
        dest = self.history_dir / f"round{rnd:02d}-{datetime.now().strftime('%Y%m%d-%H%M%S')}{self.doc.suffix}"
        shutil.copy2(self.doc, dest)
        return dest

    def git_root(self) -> Optional[Path]:
        try:
            out = subprocess.run(["git", "-C", str(self.doc.parent), "rev-parse", "--show-toplevel"],
                                 capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return Path(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None

    def git_branch(self) -> str:
        root = self.git_root()
        if not root:
            return ""
        out = subprocess.run(["git", "-C", str(root), "branch", "--show-current"], capture_output=True, text=True)
        return out.stdout.strip()

    def commit(self, message: str, extra_paths: Iterable[str] = ()) -> str:
        """Commit only the document, its listed figures, and this document's review files. Never pushes."""
        root = self.git_root()
        if not root:
            return ""
        paths = [self.doc] + [p for p in (self.findings_path, self.comments_path, self.state_path,
                                          self.record_path, self.config_path, self.root / ".gitignore") if p.exists()]
        for e in extra_paths:
            p = (self.doc.parent / e).resolve()
            if self.doc.parent.resolve() in p.parents and p.exists():
                paths.append(p)
        rel = [os.path.relpath(p, root) for p in paths]
        add = subprocess.run(["git", "-C", str(root), "add", "--", *rel], capture_output=True, text=True)
        if add.returncode != 0:
            raise AadrError("git add failed: " + add.stderr.strip())
        diff = subprocess.run(["git", "-C", str(root), "diff", "--cached", "--quiet", "--", *rel])
        if diff.returncode == 0:
            return ""
        fd, msgfile = tempfile.mkstemp(prefix="aadr-msg-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(message.strip() + "\n")
        try:
            out = subprocess.run(["git", "-C", str(root), "commit", "-q", "-F", msgfile, "--", *rel],
                                 capture_output=True, text=True)
        finally:
            os.unlink(msgfile)
        if out.returncode != 0:
            raise AadrError("git commit failed: " + (out.stderr or out.stdout).strip())
        h = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
        return h.stdout.strip()

    # -- page
    def boot(self, mode: str, token: str = "") -> dict:
        st = self.state()
        b = {
            "mode": mode, "version": VERSION, "token": token,
            "document": {"file": self.doc.name},
            "lenses": [{k: l[k] for k in ("id", "prefix", "name", "short", "on", "custom")} for l in self.lenses()],
            "round": st.get("round", 0),
            "generated": now_iso(),
            "reader": str(self.config().get("reader") or "")[:60],
            "agent": str(self.config().get("agent") or "")[:40],
        }
        if mode == "artifact":
            r = self.render_doc("artifact")
            b["document"].update({"title": r.title})
            b["findings"] = self.findings()["findings"]
            b["counts"] = self.counts()
        return b

    def page(self, mode: str = "artifact", token: str = "") -> str:
        tpl = (ASSETS / "review.html").read_text(encoding="utf-8")
        css = (ASSETS / "review.css").read_text(encoding="utf-8")
        js = (ASSETS / "review.js").read_text(encoding="utf-8")
        boot = self.boot(mode, token)
        if mode == "artifact":
            r = self.render_doc("artifact")
            doc_html, title = r.html, r.title
        else:
            doc_html, title = "", self.render_doc("local").title
        # Escape <, > and & so no string in the data can close or reopen the script element.
        data = (json.dumps(boot, ensure_ascii=False)
                .replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"))
        short = " ".join(re.sub(r"\s+", " ", title).strip().split(" ")[:4])
        fill = {
            "{{TITLE}}": aadr_md.attr(short + " review"),
            "{{DOC_TITLE}}": aadr_md.esc(title),
            "{{FILE}}": aadr_md.esc(self.doc.name),
            "/*{{CSS}}*/": css,
            "/*{{JS}}*/": js.replace("</script", "<\\/script"),
            "{{BOOT}}": data,
            "<!--{{DOC}}-->": doc_html,
        }
        rx = re.compile("|".join(re.escape(k) for k in fill))
        return rx.sub(lambda m: fill[m.group(0)], tpl)  # one pass: inserted text is never re-scanned

    def write_page(self, mode: str = "artifact", out: Optional[str] = None) -> Path:
        path = Path(out).expanduser().resolve() if out else self.build_dir / f"{self.stem}.review.html"
        write_text(path, self.page(mode))
        return path


def _pos_int(v, default):
    try:
        v = int(v)
        return v if v >= 1 else default
    except (TypeError, ValueError):
        return default


def _result_word(r):
    return {"changed": "Changed", "not-changed": "Not changed", "answered": "Answered",
            "kept": "Kept", "question": "Asked"}.get(r or "answered", "Answered")


def default_config() -> dict:
    return {
        "lenses": {l["id"]: l["default"] for l in LENSES},
        "custom_lenses": [],
        "mode": "auto",
        "git_commit": True,
        "port": 8765,
    }


def git_user_name(cwd: Path) -> str:
    try:
        out = subprocess.run(["git", "-C", str(cwd), "config", "user.name"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def guess_type(path: Path) -> str:
    return IMAGE_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
