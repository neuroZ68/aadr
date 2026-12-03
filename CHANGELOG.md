# Changelog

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
