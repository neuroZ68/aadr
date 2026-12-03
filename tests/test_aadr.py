"""AADR tests. Standard library only: python -m unittest discover -s tests"""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "aadr" / "scripts"))

import aadr  # noqa: E402
import aadr_core as core  # noqa: E402
import aadr_md  # noqa: E402
import aadr_server  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
DOC = """---
title: Test Proposal
---

# Test Proposal

## Summary

We will recruit 24 adults. Although we cannot claim anything, we might possibly help.

## Methods

Twenty participants will be recruited. See ![chart](fig.png "Chart").

| A | B |
| --- | --- |
| 1 | 2 |
"""


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="aadr-test-"))
        self.doc = self.dir / "proposal.md"
        self.doc.write_text(DOC, encoding="utf-8")
        (self.dir / "fig.png").write_bytes(PNG)
        self.rv = core.Review(self.doc)
        self.rv.init()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class MarkdownTests(unittest.TestCase):
    def test_blocks(self):
        r = aadr_md.render("# Title *x*\n\nPara\n\n- a\n  - b\n- [x] c\n\n1. one\n2. two\n\n```js\n<b>\n```\n")
        self.assertIn('<h1 id="title-x">Title <em>x</em></h1>', r.html)
        self.assertIn("<ul>", r.html)
        self.assertIn('<input type="checkbox" disabled checked>', r.html)
        self.assertIn("<ol>", r.html)
        self.assertIn('<code class="language-js">&lt;b&gt;</code>', r.html)
        self.assertEqual(r.title, "Title x")

    def test_raw_html_is_escaped(self):
        r = aadr_md.render('<script>alert(1)</script>\n\n<img src=x onerror=alert(1)> and <sup>2</sup>')
        self.assertNotIn("<script", r.html)
        self.assertNotIn("<img", r.html)
        self.assertIn("&lt;script&gt;", r.html)
        self.assertIn("<sup>2</sup>", r.html)

    def test_unsafe_links_blocked(self):
        for url in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,x", "file:///etc/passwd", "//evil.example"):
            r = aadr_md.render(f"[x]({url})")
            self.assertNotIn("href", r.html, url)
        r = aadr_md.render("[ok](https://example.org/a_b) [rel](notes.md#x) [frag](#top)")
        self.assertEqual(r.html.count("href="), 3)

    def test_images_need_the_resolver(self):
        r = aadr_md.render("![alt](a.png)")
        self.assertIn("aadr-img-missing", r.html)
        r = aadr_md.render("![alt](a.png)", resolve_image=lambda s: "data:image/png;base64,AA")
        self.assertIn('<figure><img src="data:image/png;base64,AA" alt="alt"', r.html)

    def test_tables_footnotes_refs(self):
        r = aadr_md.render("| a | b |\n|:--|--:|\n| `x|y` | 2 |\n\nNote[^n] and [ref][r].\n\n[^n]: Foot.\n[r]: https://r.example\n")
        self.assertIn('<th style="text-align:left">a</th>', r.html)
        self.assertIn("<code>x|y</code>", r.html)
        self.assertIn('id="fn-n"', r.html)
        self.assertIn('href="https://r.example"', r.html)

    def test_text_extraction(self):
        r = aadr_md.render("A **bold** [link](https://x.org) and `code`.")
        self.assertEqual(aadr_md.html_to_text(r.html), "A bold link and code.")


class FindingTests(Tmp):
    def test_numbering_is_stable(self):
        added, warn = self.rv.add_findings([
            {"lens": "vague", "quote": "might possibly help", "note": "Hedged."},
            {"lens": "consistency", "quote": "Twenty participants will be recruited.", "note": "24 vs 20."},
            {"lens": "vague", "quote": "We will recruit 24 adults.", "note": "Who?"},
        ])
        self.assertEqual(added, ["V1", "C1", "V2"])
        self.assertEqual(warn, [])
        self.rv.set_findings(["V2"], "fixed", "Named the population.")
        added, _ = self.rv.add_findings([{"lens": "vague", "quote": "Test Proposal", "note": "x"}])
        self.assertEqual(added, ["V3"])  # V2 is never reused
        self.assertEqual(self.rv.counts()["open"], 3)

    def test_guards(self):
        added, warn = self.rv.add_findings([
            {"lens": "nope", "note": "x"},
            {"lens": "redundancy", "note": "off by default"},
            {"lens": "gaps", "quote": "text that is not there", "note": "missing"},
            {"lens": "gaps", "note": ""},
        ])
        self.assertEqual(added, ["G1"])
        self.assertTrue(any("unknown lens" in w for w in warn))
        self.assertTrue(any("is off" in w for w in warn))
        self.assertTrue(any("not found" in w for w in warn))
        self.assertTrue(any("needs a note" in w for w in warn))
        _, warn = self.rv.add_findings([{"lens": "gaps", "quote": "text that is not there", "note": "again"}])
        self.assertTrue(any("already covers" in w for w in warn))

    def test_loose_quote_match(self):
        self.doc.write_text("Some **bold** text with “curly” quotes.\n", encoding="utf-8")
        self.assertEqual(self.rv.locate('Some bold text with "curly" quotes.'), 1)
        self.assertEqual(self.rv.locate("Some **bold** text"), 1)

    def test_lenses_switch(self):
        self.rv.set_lenses(on=["redundancy"], off=["facts"])
        lm = self.rv.lens_map()
        self.assertTrue(lm["redundancy"]["on"])
        self.assertFalse(lm["facts"]["on"])
        with self.assertRaises(core.AadrError):
            self.rv.set_lenses(on=["nope"])

    def test_custom_lens(self):
        cfg = json.loads(self.rv.config_path.read_text())
        cfg["custom_lenses"] = [
            {"id": "house-style", "prefix": "H", "name": "House style", "instructions": "Use compared with."},
            {"id": "clash", "prefix": "G", "name": "Clashes with gaps"},
        ]
        self.rv.config_path.write_text(json.dumps(cfg))
        lm = self.rv.lens_map()
        self.assertIn("house-style", lm)
        self.assertNotIn("clash", lm)
        added, _ = self.rv.add_findings([{"lens": "house-style", "note": "x"}])
        self.assertEqual(added, ["H1"])


class CommentTests(Tmp):
    def test_round_trip(self):
        c = self.rv.add_comment("Say who.", quote="We will recruit 24 adults.", section="Summary", send=False)
        self.assertEqual(c["status"], "draft")
        self.assertEqual(self.rv.pending()["pending"], [])
        self.rv.send_comment(c["id"])
        res = self.rv.wait(timeout=5, settle=0.1, interval=0.05)
        self.assertEqual([p["id"] for p in res["pending"]], [c["id"]])
        self.rv.agent_reply(c["id"], "Named the population.", result="changed", resolve=True)
        self.assertEqual(self.rv.pending()["pending"], [])
        res = self.rv.wait(timeout=0.3, settle=0.05, interval=0.05)
        self.assertTrue(res.get("timeout"))

    def test_wait_wakes_on_send(self):
        def later():
            time.sleep(0.3)
            self.rv.add_comment("Late one.", send=True)
        threading.Thread(target=later).start()
        t0 = time.monotonic()
        res = self.rv.wait(timeout=5, settle=0.1, interval=0.05)
        self.assertEqual(len(res["pending"]), 1)
        self.assertLess(time.monotonic() - t0, 3)

    def test_question_stays_open(self):
        c = self.rv.add_comment("Which test?", send=True)
        c = self.rv.agent_reply(c["id"], "Paired or unpaired?", result="question", resolve=True)
        self.assertEqual(c["status"], "answered")

    def test_fix_and_keep(self):
        self.rv.add_findings([{"lens": "vague", "quote": "might possibly help", "note": "Hedged."}])
        c = self.rv.request_fix("V1")
        self.assertEqual((c["kind"], c["finding"], c["status"]), ("fix", "V1", "sent"))
        self.rv.set_findings(["V1"], "kept", "As written.", by="user")
        p = self.rv.pending()
        self.assertEqual(p["events"][0]["finding"], "V1")
        self.assertNotIn("delivered", p["events"][0])
        self.assertEqual(self.rv.pending()["events"], [])

    def test_only_drafts_delete(self):
        c = self.rv.add_comment("x", send=True)
        with self.assertRaises(core.AadrError):
            self.rv.delete_comment(c["id"])


class GrillTests(Tmp):
    Q = [{"title": "Population", "question": "Should the 24 adults be named as a group?", "recommend": "Yes: name the group.",
          "quote": "We will recruit 24 adults.", "section": "Summary"},
         {"question": "Which count is right?", "recommend": "24", "quote": "not in the text", "section": "Methods"},
         {"question": "No recommendation"}]

    def test_round_of_questions(self):
        self.rv.request_grill()
        p = self.rv.pending()["pending"]
        self.assertEqual([x["kind"] for x in p], ["grill"])
        rnd, ids, warn = self.rv.ask(self.Q)
        self.assertEqual((rnd, ids), (1, ["c2", "c3"]))
        self.assertTrue(any("needs a recommended answer" in w for w in warn))
        self.assertTrue(any("quote not found" in w for w in warn))
        cs = {c["id"]: c for c in self.rv.comments()["comments"]}
        self.assertEqual(cs["c3"]["quote"], "")  # kept beside its section
        self.assertEqual(cs["c2"]["status"], "answered")
        # answers wait for the round
        self.rv.user_reply("c2", "Yes.", send=False)
        self.rv.user_reply("c3", "20, actually.", send=False)
        self.assertEqual([x["id"] for x in self.rv.pending()["pending"]], ["c1"])
        with self.assertRaises(core.AadrError):
            self.rv.delete_comment("c2")
        self.rv.send_all()
        got = {x["id"]: x for x in self.rv.pending()["pending"]}
        self.assertEqual(got["c2"]["thread"][0]["recommend"], "Yes: name the group.")
        self.assertEqual(got["c2"]["grill_round"], 1)
        rnd, _, _ = self.rv.ask(self.Q[:1])
        self.assertEqual(rnd, 2)
        out = self.rv.record(by="Zimu Li")
        self.assertIn("Question 1.1: Population | Summary | Decided: Yes: name the group. (accepted)", out)
        self.assertIn("Decided: 20, actually.", out)

    def test_cli_ask(self):
        f = self.dir / "q.json"
        f.write_text(json.dumps(self.Q[:2]))
        self.assertEqual(aadr.main(["ask", str(self.doc), "--json", str(f)]), 0)
        self.assertEqual(aadr.main(["resolve", str(self.doc), "c1", "c2"]), 0)
        self.assertTrue(all(c["status"] == "resolved" for c in self.rv.comments()["comments"]))
        f.write_text("[]")
        self.assertEqual(aadr.main(["ask", str(self.doc), "--json", str(f)]), 1)


class RecordTests(Tmp):
    def test_record_round(self):
        self.rv.add_findings([{"lens": "vague", "quote": "might possibly help", "note": "Hedged | piped."}])
        c = self.rv.add_comment("Line one\nline two | pipe", send=True)
        self.rv.agent_reply(c["id"], "Done.", result="changed", commit="abc1234", resolve=True)
        self.rv.set_findings(["V1"], "fixed", "Cut the hedge.")
        out = self.rv.record(by="Zimu Li")
        self.assertIn("## Round 1", out)
        self.assertIn("Comment: Line one line two / pipe", out)
        self.assertIn("(commit abc1234)", out)
        self.assertIn("Fixed: Cut the hedge.", out)
        self.assertEqual(self.rv.state()["round"], 1)
        self.assertEqual(self.rv.record(by="Zimu Li"), "")
        self.assertIn("# AADR record: proposal.md", self.rv.record_path.read_text())

    def test_name_rule(self):
        self.assertEqual(core.safe_name("Zimu Li"), "Zimu Li")
        self.assertEqual(core.safe_name("$(rm -rf ~)"), "a reviewer")


class PageTests(Tmp):
    def test_artifact_page_is_self_contained(self):
        self.doc.write_text(DOC + "\nText with </script><script>alert(1)</script> inside.\n", encoding="utf-8")
        self.rv.add_findings([{"lens": "vague", "quote": "might possibly help", "note": "</script><script>alert(2)</script>"}])
        html = self.rv.page("artifact")
        self.assertTrue(html.startswith("<!DOCTYPE html>"))
        self.assertNotIn("<script src", html)
        self.assertEqual(html.count("<script"), 2)  # the boot JSON and the page script
        self.assertNotIn("alert(1)</script>", html.replace("&lt;/script&gt;", ""))
        self.assertIn("data:image/png;base64,", html)
        boot = html.split('id="aadr-boot">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(boot)["findings"][0]["note"], "</script><script>alert(2)</script>")
        for marker in ("{{BOOT}}", "/*{{CSS}}*/", "<!--{{DOC}}-->"):
            self.assertNotIn(marker, html)

    def test_names_reach_the_page(self):
        self.rv.set_names(reader="Zimu Li", agent="Codex")
        boot = self.rv.boot("local", "t")
        self.assertEqual((boot["reader"], boot["agent"]), ("Zimu Li", "Codex"))
        with self.assertRaises(core.AadrError):
            self.rv.set_names(agent="<script>")
        html = self.rv.page("local", "t")
        for marker in ('id="pins"', 'id="pop"', 'id="sel"', 'id="show-resolved"'):
            self.assertIn(marker, html)

    def test_placeholders_in_document_are_not_filled(self):
        self.doc.write_text("# {{BOOT}} /*{{JS}}*/\n\n<!--{{DOC}}--> {{TITLE}}\n", encoding="utf-8")
        html = self.rv.page("artifact")
        self.assertIn("{{BOOT}}", html.split('id="doc"')[1])

    @unittest.skipIf(os.name == "nt", "symlinks need privileges on Windows")
    def test_images_outside_folder_not_embedded(self):
        outside = Path(tempfile.mkdtemp(prefix="aadr-out-"))
        try:
            (outside / "secret.png").write_bytes(PNG)
            os.symlink(outside / "secret.png", self.dir / "link.png")
            self.doc.write_text("![a](link.png)\n\n![b](../" + outside.name + "/secret.png)\n", encoding="utf-8")
            html = self.rv.render_doc("artifact").html
            self.assertNotIn("data:image", html)
        finally:
            shutil.rmtree(outside, ignore_errors=True)


class ServerTests(Tmp):
    def setUp(self):
        super().setUp()
        self.srv = aadr_server.make_server(self.rv, 0)
        self.base = f"http://127.0.0.1:{self.srv.port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def req(self, path, body=None, token=True, headers=None):
        h = {"Content-Type": "application/json"}
        if token:
            h["X-AADR-Token"] = self.srv.token
        h.update(headers or {})
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, headers=h, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_page_and_state(self):
        code, body = self.req("/", token=False)
        self.assertEqual(code, 200)
        self.assertIn(self.srv.token.encode(), body)
        code, body = self.req("/api/state")
        self.assertEqual(code, 200)
        st = json.loads(body)
        self.assertIn("Test Proposal", st["document"]["title"])
        code, body = self.req(f"/api/state?v={st['v']}")
        self.assertTrue(json.loads(body)["unchanged"])

    def test_guards(self):
        self.assertEqual(self.req("/api/state", token=False)[0], 403)
        self.assertEqual(self.req("/api/comment", {"text": "x"}, token=False)[0], 403)
        self.assertEqual(self.req("/api/comment", {"text": "x"}, headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.req("/", token=False, headers={"Host": "evil.example"})[0], 421)
        self.assertEqual(self.req("/api/comment", {"text": "x"}, headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.req("/files/../proposal.md", token=False)[0], 404)
        self.assertEqual(self.req("/files/.aadr/config.json", token=False)[0], 404)
        self.assertEqual(self.req("/files/fig.png", token=False)[0], 200)

    def test_comment_flow(self):
        code, body = self.req("/api/comment", {"text": "Say who.", "quote": "We will recruit 24 adults.", "send": True})
        self.assertEqual(code, 200)
        cid = json.loads(body)["id"]
        self.assertEqual(self.rv.pending()["pending"][0]["id"], cid)
        self.rv.add_findings([{"lens": "vague", "quote": "might possibly help", "note": "Hedged."}])
        self.assertEqual(self.req("/api/finding/V1/keep", {})[0], 200)
        self.assertEqual(self.rv.findings()["findings"][0]["status"], "kept")
        self.assertEqual(self.req("/api/lenses", {"on": ["structure"]})[0], 200)
        self.assertTrue(self.rv.lens_map()["structure"]["on"])
        self.assertEqual(self.req("/api/finding/Z9/keep", {})[0], 400)
        self.assertEqual(self.req("/api/grill", {})[0], 200)
        self.rv.ask([{"question": "Who?", "recommend": "Adults."}])
        qid = self.rv.comments()["comments"][-1]["id"]
        self.assertEqual(self.req(f"/api/comment/{qid}/reply", {"text": "Yes.", "send": False})[0], 200)
        self.assertEqual(self.rv.comments()["comments"][-1]["status"], "draft")


class GitTests(Tmp):
    def setUp(self):
        super().setUp()
        if not shutil.which("git"):
            self.skipTest("git not installed")
        env = {"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
               "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        os.environ.update(env)
        run = lambda *a: subprocess.run(["git", "-C", str(self.dir), *a], check=True, capture_output=True)
        run("init", "-q")
        (self.dir / "other.txt").write_text("unrelated")
        run("add", "proposal.md")
        run("commit", "-qm", "draft")
        run("add", "other.txt")  # staged but must not be committed by AADR

    def test_commit_only_review_files(self):
        self.doc.write_text(DOC + "\nEdited.\n", encoding="utf-8")
        h = self.rv.commit("proposal: review round 1")
        self.assertRegex(h, r"^[0-9a-f]{7,}$")
        files = subprocess.run(["git", "-C", str(self.dir), "show", "--name-only", "--format=", "HEAD"],
                               capture_output=True, text=True).stdout.split()
        self.assertIn("proposal.md", files)
        self.assertNotIn("other.txt", files)
        self.assertEqual(self.rv.commit("nothing new"), "")


class CliTests(Tmp):
    def test_cli(self):
        f = self.dir / "f.json"
        f.write_text(json.dumps([{"lens": "gaps", "quote": "We will recruit 24 adults.", "note": "Who?"}]))
        self.assertEqual(aadr.main(["finding", "add", str(self.doc), "--json", str(f)]), 0)
        self.assertEqual(aadr.main(["finding", "set", str(self.doc), "G1", "--status", "fixed", "--note", "ok"]), 0)
        self.assertEqual(aadr.main(["lenses", str(self.doc), "--off", "facts"]), 0)
        self.assertEqual(aadr.main(["render", str(self.doc)]), 0)
        self.assertTrue((self.rv.build_dir / "proposal.review.html").exists())
        self.assertEqual(aadr.main(["status", str(self.doc), "--json"]), 0)
        self.assertEqual(aadr.main(["finding", "set", str(self.doc), "Q1", "--status", "fixed"]), 1)
        self.assertEqual(aadr.main(["wait", str(self.doc), "--timeout", "0.2"]), 2)
        self.assertEqual(aadr.main(["stop", str(self.doc)]), 0)


if __name__ == "__main__":
    unittest.main()
