# Changelog

## 0.1.0 · 2026-12-03

First public release, adapted from the internal AADR 0.19.1 and rewritten to work with any agent and any Markdown document.

- Twelve switchable review lenses (gaps, defensive writing, vague points, fact check, unsupported claims, inconsistencies, undefined terms, logic, cross-references, padding, organization, actionability) and custom lenses in `.aadr/config.json`.
- Two transports for the same comment loop: a private Claude artifact, or a local review page on `127.0.0.1` with `aadr wait`.
- Stable finding IDs, verbatim-quote checks, a per-round review record, snapshots, and git commits that never push.
- A standard-library Markdown renderer, server, and CLI (Python 3.9+, no dependencies).
- Claude Code and Codex plugin manifests, an `install.sh` for plain skill folders, and the "Slop to Peak" example.
