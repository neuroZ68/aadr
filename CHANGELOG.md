# Changelog

## 0.4.0 · 2026-12-03

- **Every review grills the author.** Grilling is no longer a separate mode behind a button: the first pass ends with round 1 of questions, and each later round asks the next frontier. A problem the agent can fix is a finding with a suggestion; a problem only the author can settle is a question linked to its finding (`"finding": "A1"`), and that finding shows **Answer question 1.2** instead of Fix. Say "no questions" to get only the findings.
- Removed the Grill me button and its request kind.
- The example ships its first round of questions: `examples/slop-to-peak.questions.json`.

## 0.3.0 · 2026-12-03

- **Grill me.** The agent interviews the author about the decisions behind the document, adapted from Matt Pocock's `grilling` skill ([mattpocock/skills](https://github.com/mattpocock/skills), MIT). It asks one round at a time (the whole frontier of decisions whose prerequisites are settled), each question with a recommended answer worded so "yes" accepts it, looks up facts itself, and edits nothing until the reader confirms the decisions. On the local page the questions arrive as speech bubbles with a Yes button, answers wait for **Send answers**, and the record logs each decision.
- New commands: `aadr ask DOC --json FILE` posts a round of questions; `aadr resolve` takes several thread ids.
- A replacement page started right after `aadr stop` keeps its port instead of moving to the next one. Address reuse is off on Windows, where it would let a second process bind a port in use.

## 0.2.0 · 2026-12-03

- The local review page now comments the way Claude artifacts do: select text, write in a pop-up card with an `@Agent` chip and a **Send to your agent** checkbox, and each thread stays in the text as a speech bubble. Bubbles pulse while the agent works, show the agent's avatar when it replies, and open into a thread with avatars, times, the agent's commit, reply, and resolve. On a phone, threads open as a bottom sheet.
- `aadr serve --agent NAME --reader NAME` labels the agent's replies and puts the reader's initials on their bubbles.
- Fixed: the page data embedded in the review page now escapes `<`, `>`, and `&` as JSON unicode escapes (a comment containing `<!--` used to break the page).
- The CLI prints UTF-8 on Windows consoles. CI runs Linux jobs on Ubuntu 24.04, which still ships Python 3.9.
- README: a demo GIF and screenshots of the comment card, threads, lenses, and the phone layout.

## 0.1.0 · 2026-12-03

First public release, adapted from the internal AADR 0.19.1 and rewritten to work with any agent and any Markdown document.

- Twelve switchable review lenses (gaps, defensive writing, vague points, fact check, unsupported claims, inconsistencies, undefined terms, logic, cross-references, padding, organization, actionability) and custom lenses in `.aadr/config.json`.
- Two transports for the same comment loop: a private Claude artifact, or a local review page on `127.0.0.1` with `aadr wait`.
- Stable finding IDs, verbatim-quote checks, a per-round review record, snapshots, and git commits that never push.
- A standard-library Markdown renderer, server, and CLI (Python 3.9+, no dependencies).
- Claude Code and Codex plugin manifests, an `install.sh` for plain skill folders, and the "Slop to Peak" example.
