#!/usr/bin/env python3
"""AADR: Agent Assisted Document Review.

The command line the agent drives. Python 3.9 or later, standard library only.

  aadr.py init DOC                      set up .aadr/ beside the document
  aadr.py lenses DOC [--on a,b] [--off c]
  aadr.py finding add DOC --json FILE   add findings (a JSON list; "-" reads stdin)
  aadr.py finding set DOC ID.. --status fixed|kept|withdrawn|open [--note TEXT]
  aadr.py finding edit DOC ID [--note ..] [--suggestion ..] [--quote ..]
  aadr.py finding list DOC [--status open] [--lens vague] [--json]
  aadr.py render DOC [--local] [-o OUT]   build the review page (artifact by default)
  aadr.py serve DOC [--background] [--open] [--port N]
  aadr.py stop DOC
  aadr.py wait DOC [--timeout 600]      block until the reader sends comments (JSON out)
  aadr.py pending DOC                   the same, without waiting
  aadr.py reply DOC CID --text-file F --result changed [--commit H] [--resolve]
  aadr.py resolve DOC CID
  aadr.py snapshot DOC                  keep a copy before editing
  aadr.py commit DOC -m MESSAGE         commit the document and its review files (never pushes)
  aadr.py record DOC [--by NAME] [--rows FILE] [--note TEXT]
  aadr.py artifact DOC [--url URL]      remember or show the artifact link
  aadr.py status DOC [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aadr_core as core  # noqa: E402


def _read_text_arg(text, path):
    if path:
        return sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    return text or ""


def _out(obj, as_json):
    if as_json:
        print(json.dumps(obj, indent=2, ensure_ascii=False))
    return obj


def _server_alive(rv: core.Review):
    info = core.read_json(rv.server_path, {})
    if not info.get("url"):
        return None
    try:
        with urllib.request.urlopen(info["url"] + "favicon.ico", timeout=1.5):
            return info
    except Exception:
        return None


# ---------------------------------------------------------------- commands


def cmd_init(a):
    rv = core.Review(a.doc)
    rv.init()
    on = [l for l in rv.lenses() if l["on"]]
    print(f"AADR ready for {rv.doc.name}")
    print(f"  state:  {rv.dir}")
    print(f"  config: {rv.config_path}")
    print("  lenses on: " + ", ".join(f"{l['id']} ({l['prefix']})" for l in on))
    off = [l["id"] for l in rv.lenses() if not l["on"]]
    if off:
        print("  lenses off: " + ", ".join(off))
    root = rv.git_root()
    print(f"  git: {'branch ' + (rv.git_branch() or '(detached)') + ' in ' + str(root) if root else 'not a git repository'}")


def cmd_lenses(a):
    rv = core.Review(a.doc)
    rv.ensure()
    split = lambda s: [x.strip() for x in (s or "").split(",") if x.strip()]
    lenses = rv.set_lenses(split(a.on), split(a.off)) if (a.on or a.off) else rv.lenses()
    if a.json:
        return _out(lenses, True)
    for l in lenses:
        mark = "on " if l["on"] else "off"
        print(f"[{mark}] {l['prefix']:<2} {l['id']:<14} {l['name']}: {l['short']}")


def cmd_finding(a):
    rv = core.Review(a.doc)
    rv.ensure()
    if a.fcmd == "add":
        if a.json_file:
            raw = _read_text_arg(None, a.json_file)
            try:
                items = json.loads(raw)
            except json.JSONDecodeError as e:
                raise core.AadrError(f"findings JSON does not parse: {e}")
            if isinstance(items, dict):
                items = items.get("findings", [items])
        else:
            if not (a.lens and a.note):
                raise core.AadrError("give --json FILE, or at least --lens and --note")
            items = [{k: v for k, v in dict(lens=a.lens, quote=a.quote, note=a.note, suggestion=a.suggestion,
                                              section=a.section, severity=a.severity, occurrence=a.occurrence,
                                              verdict=a.verdict, sources=a.source, **{"for": a.for_}).items()
                      if v not in (None, "", [])}]
        added, warnings = rv.add_findings(items)
        print("added: " + (", ".join(added) if added else "none"))
        for w in warnings:
            print("warning: " + w)
        print("open: " + rv.open_summary())
    elif a.fcmd == "set":
        changed = rv.set_findings(a.ids, a.status, a.note or "")
        print(f"{a.status}: " + (", ".join(changed) if changed else "nothing changed"))
        print("open: " + rv.open_summary())
    elif a.fcmd == "edit":
        f = rv.update_finding(a.id, note=a.note, suggestion=a.suggestion, quote=a.quote, section=a.section,
                              severity=a.severity, occurrence=a.occurrence)
        print(f"updated {f['id']}")
    elif a.fcmd == "list":
        fs = rv.findings()["findings"]
        if a.status:
            fs = [f for f in fs if f["status"] == a.status]
        if a.lens:
            fs = [f for f in fs if f["lens"] == a.lens]
        if a.json:
            return _out(fs, True)
        for f in fs:
            q = core.one_line(f.get("quote", ""), 70)
            print(f"{f['id']:<5} {f['status']:<9} {f['lens']:<12} {core.one_line(f['note'], 90)}" + (f'  "{q}"' if q else ""))
        print("open: " + rv.open_summary())


def cmd_render(a):
    rv = core.Review(a.doc)
    rv.ensure()
    path = rv.write_page("local" if a.local else "artifact", a.output)
    size = path.stat().st_size
    print(str(path))
    if size > 15 * 1024 * 1024:
        print(f"warning: the page is {size // 1024 // 1024} MB; artifacts are limited to 16 MB", file=sys.stderr)


def cmd_serve(a):
    rv = core.Review(a.doc)
    rv.ensure()
    if a.reader is not None or a.agent is not None:
        rv.set_names(reader=a.reader, agent=a.agent)
    live = _server_alive(rv)
    if live:
        print(f"AADR review page: {live['url']} (already running, pid {live['pid']})")
        return
    port = a.port if a.port is not None else int(rv.config().get("port", 8765) or 0)
    if a.background:
        log = open(rv.dir / "server.log", "ab")
        cmd = [sys.executable, "-I", str(Path(__file__).resolve()), "serve", str(rv.doc), "--port", str(port)]
        kw = {"stdout": log, "stderr": log, "stdin": subprocess.DEVNULL, "cwd": str(rv.dir)}
        if os.name == "nt":
            kw["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        if rv.server_path.exists():
            rv.server_path.unlink()
        proc = subprocess.Popen(cmd, **kw)
        for _ in range(100):
            info = core.read_json(rv.server_path, {})
            if info.get("pid") == proc.pid:
                print(f"AADR review page: {info['url']} (pid {proc.pid}; stop with: aadr.py stop)")
                if a.open:
                    import webbrowser
                    webbrowser.open(info["url"])
                return
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        raise core.AadrError(f"the server did not start; see {rv.dir / 'server.log'}")
    import aadr_server
    aadr_server.serve(rv, port=port, open_browser=a.open)


def cmd_stop(a):
    rv = core.Review(a.doc)
    info = core.read_json(rv.server_path, {})
    pid = info.get("pid")
    if not pid:
        print("no server is running for this document")
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        else:
            os.kill(int(pid), 15)
    except ProcessLookupError:
        pass
    for _ in range(30):
        if not rv.server_path.exists():
            break
        time.sleep(0.1)
    if rv.server_path.exists():
        rv.server_path.unlink()
    print(f"stopped the review page (pid {pid})")


def cmd_wait(a):
    rv = core.Review(a.doc)
    res = rv.wait(timeout=a.timeout, settle=a.settle)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 2 if res.get("timeout") else 0


def cmd_pending(a):
    rv = core.Review(a.doc)
    rv.ensure()
    print(json.dumps(rv.pending(), indent=2, ensure_ascii=False))


def cmd_reply(a):
    rv = core.Review(a.doc)
    text = _read_text_arg(a.text, a.text_file)
    c = rv.agent_reply(a.cid, text, result=a.result, commit=a.commit or "", resolve=a.resolve)
    print(f"{c['id']}: {c['status']}")


def cmd_resolve(a):
    rv = core.Review(a.doc)
    for cid in a.cid:
        c = rv.resolve_comment(cid, by="agent")
        print(f"{c['id']}: {c['status']}")


def cmd_ask(a):
    rv = core.Review(a.doc)
    rv.ensure()
    raw = _read_text_arg(None, a.json_file)
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as e:
        raise core.AadrError(f"questions JSON does not parse: {e}")
    if isinstance(items, dict):
        items = items.get("questions", [items])
    rnd, added, warnings = rv.ask(items)
    print(f"round {rnd}: " + (", ".join(added) if added else "no questions added"))
    for w in warnings:
        print("warning: " + w)
    return 0 if added else 1


def cmd_snapshot(a):
    rv = core.Review(a.doc)
    rv.ensure()
    print(str(rv.snapshot()))


def cmd_commit(a):
    rv = core.Review(a.doc)
    rv.ensure()
    if not rv.config().get("git_commit", True):
        print("git commits are off in .aadr/config.json")
        return
    msg = _read_text_arg(a.message, a.message_file)
    if not msg.strip():
        raise core.AadrError("give a commit message with -m or --message-file")
    h = rv.commit(msg, a.figure or [])
    if h:
        print(h)
    elif rv.git_root():
        print("nothing to commit")
    else:
        print("not a git repository; nothing committed (aadr.py snapshot keeps copies instead)")


def cmd_record(a):
    rv = core.Review(a.doc)
    rv.ensure()
    rows = None
    if a.rows:
        rows = json.loads(_read_text_arg(None, a.rows))
        if not isinstance(rows, list):
            raise core.AadrError("--rows must be a JSON list of {item, where, result}")
    out = rv.record(by=a.by or "", extra_rows=rows, note=a.note or "")
    print(out if out else "nothing new to record")


def cmd_artifact(a):
    rv = core.Review(a.doc)
    rv.ensure()
    if a.url:
        rv.update_state(artifact={"url": a.url, "saved": core.now_iso()})
    art = rv.state().get("artifact")
    print(art["url"] if art else "no artifact recorded for this document")


def cmd_status(a):
    rv = core.Review(a.doc)
    rv.ensure()
    st = rv.state()
    c = rv.counts()
    live = _server_alive(rv)
    info = {
        "document": str(rv.doc), "round": st.get("round", 0), "counts": c,
        "lenses_on": [l["id"] for l in rv.lenses() if l["on"]],
        "artifact": (st.get("artifact") or {}).get("url"),
        "server": live["url"] if live else None,
        "git": {"root": str(rv.git_root() or ""), "branch": rv.git_branch()},
        "record": str(rv.record_path) if rv.record_path.exists() else None,
    }
    if a.json:
        return _out(info, True)
    print(f"{rv.doc.name}: round {info['round']}, {rv.open_summary()}, "
          f"{c['fixed']} fixed, {c['kept']} kept, {c['withdrawn']} withdrawn")
    cc = c["comments"]
    print(f"comments: {cc['sent']} waiting for the agent, {cc['answered']} answered, "
          f"{cc['resolved']} resolved, {cc['draft']} drafts")
    print("lenses on: " + ", ".join(info["lenses_on"]))
    if info["artifact"]:
        print("artifact: " + info["artifact"])
    if info["server"]:
        print("review page: " + info["server"])
    if info["git"]["root"]:
        print(f"git: {info['git']['branch'] or '(detached)'} in {info['git']['root']}")


# ---------------------------------------------------------------- parser


def build_parser():
    p = argparse.ArgumentParser(prog="aadr.py", description="Agent Assisted Document Review")
    p.add_argument("--version", action="version", version=f"aadr {core.VERSION}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def doc(sp):
        sp.add_argument("doc", help="the Markdown document under review")
        return sp

    doc(sub.add_parser("init", help="set up review state beside the document")).set_defaults(fn=cmd_init)

    sp = doc(sub.add_parser("lenses", help="list or switch lenses"))
    sp.add_argument("--on", help="comma-separated lens ids to switch on")
    sp.add_argument("--off", help="comma-separated lens ids to switch off")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_lenses)

    fp = sub.add_parser("finding", help="add, set, edit, or list findings")
    fsub = fp.add_subparsers(dest="fcmd", required=True)
    sp = doc(fsub.add_parser("add"))
    sp.add_argument("--json", dest="json_file", help="JSON list of findings, or - for stdin")
    sp.add_argument("--lens")
    sp.add_argument("--quote")
    sp.add_argument("--note")
    sp.add_argument("--suggestion")
    sp.add_argument("--section")
    sp.add_argument("--for", dest="for_")
    sp.add_argument("--severity", choices=core.SEVERITIES)
    sp.add_argument("--occurrence", type=int)
    sp.add_argument("--verdict")
    sp.add_argument("--source", action="append")
    sp = doc(fsub.add_parser("set"))
    sp.add_argument("ids", nargs="+")
    sp.add_argument("--status", required=True, choices=core.FINDING_STATUSES)
    sp.add_argument("--note", help="what was done, one sentence")
    sp = doc(fsub.add_parser("edit"))
    sp.add_argument("id")
    for k in ("note", "suggestion", "quote", "section"):
        sp.add_argument("--" + k)
    sp.add_argument("--severity", choices=core.SEVERITIES)
    sp.add_argument("--occurrence", type=int)
    sp = doc(fsub.add_parser("list"))
    sp.add_argument("--status", choices=core.FINDING_STATUSES)
    sp.add_argument("--lens")
    sp.add_argument("--json", action="store_true")
    fp.set_defaults(fn=cmd_finding)

    sp = doc(sub.add_parser("render", help="build the review page"))
    sp.add_argument("--local", action="store_true", help="the local-server variant (default: self-contained artifact)")
    sp.add_argument("-o", "--output")
    sp.set_defaults(fn=cmd_render)

    sp = doc(sub.add_parser("serve", help="run the local review page"))
    sp.add_argument("--port", type=int)
    sp.add_argument("--open", action="store_true", help="open it in the default browser")
    sp.add_argument("--background", action="store_true", help="start it detached and return")
    sp.add_argument("--agent", help="your name on the page, for example Codex (saved in .aadr/config.json)")
    sp.add_argument("--reader", help="the reader's name; their bubbles show its initials (saved)")
    sp.set_defaults(fn=cmd_serve)

    doc(sub.add_parser("stop", help="stop the local review page")).set_defaults(fn=cmd_stop)

    sp = doc(sub.add_parser("wait", help="block until the reader sends comments"))
    sp.add_argument("--timeout", type=float, default=600)
    sp.add_argument("--settle", type=float, default=2.0, help="seconds without new sends before returning")
    sp.set_defaults(fn=cmd_wait)

    doc(sub.add_parser("pending", help="print sent comments without waiting")).set_defaults(fn=cmd_pending)

    sp = doc(sub.add_parser("reply", help="answer a comment thread"))
    sp.add_argument("cid")
    sp.add_argument("--text")
    sp.add_argument("--text-file", help="file with the reply, or - for stdin")
    sp.add_argument("--result", default="answered", choices=core.RESULTS)
    sp.add_argument("--commit")
    sp.add_argument("--resolve", action="store_true")
    sp.set_defaults(fn=cmd_reply)

    sp = doc(sub.add_parser("resolve", help="resolve comment threads"))
    sp.add_argument("cid", nargs="+")
    sp.set_defaults(fn=cmd_resolve)

    sp = doc(sub.add_parser("ask", help="post one round of questions for the reader (grilling)"))
    sp.add_argument("--json", dest="json_file", required=True, metavar="FILE",
                    help="a JSON list of {question, recommend, title, quote, section, finding}; - for stdin")
    sp.set_defaults(fn=cmd_ask)

    doc(sub.add_parser("snapshot", help="copy the document into history before editing")).set_defaults(fn=cmd_snapshot)

    sp = doc(sub.add_parser("commit", help="commit the document and its review files"))
    sp.add_argument("-m", "--message")
    sp.add_argument("--message-file")
    sp.add_argument("--figure", action="append", help="a figure path (relative to the document) to include")
    sp.set_defaults(fn=cmd_commit)

    sp = doc(sub.add_parser("record", help="append this round to the review record"))
    sp.add_argument("--by")
    sp.add_argument("--rows", help="JSON list of {item, where, result} rows to add (artifact comments)")
    sp.add_argument("--note")
    sp.set_defaults(fn=cmd_record)

    sp = doc(sub.add_parser("artifact", help="remember or show the artifact link"))
    sp.add_argument("--url")
    sp.set_defaults(fn=cmd_artifact)

    sp = doc(sub.add_parser("status", help="summary of the review"))
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_status)
    return p


def main(argv=None):
    if sys.version_info < (3, 9):
        print("aadr needs Python 3.9 or later", file=sys.stderr)
        return 1
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    args = build_parser().parse_args(argv)
    try:
        rc = args.fn(args)
    except core.AadrError as e:
        print(f"aadr: {e}", file=sys.stderr)
        return 1
    return rc if isinstance(rc, int) else 0


if __name__ == "__main__":
    sys.exit(main())
