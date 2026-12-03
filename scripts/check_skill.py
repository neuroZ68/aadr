#!/usr/bin/env python3
"""Check the skill's front matter and that the plugin manifests agree.

- SKILL.md has a name and a description of at most 1024 characters
  (the limit claude.ai and several agents enforce).
- The version in every manifest matches aadr_core.VERSION.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors = []

skill = (ROOT / "skills/aadr/SKILL.md").read_text(encoding="utf-8")
m = re.match(r"\A---\n(.*?)\n---\n", skill, re.S)
if not m:
    errors.append("SKILL.md: no front matter")
else:
    fm = dict(re.findall(r"^(name|description):\s*(.*)$", m.group(1), re.M))
    if fm.get("name") != "aadr":
        errors.append("SKILL.md: name must be 'aadr'")
    d = fm.get("description", "")
    if not d:
        errors.append("SKILL.md: missing description")
    elif len(d) > 1024:
        errors.append(f"SKILL.md: description is {len(d)} characters (max 1024)")
    else:
        print(f"SKILL.md description: {len(d)}/1024 characters")

core = (ROOT / "skills/aadr/scripts/aadr_core.py").read_text(encoding="utf-8")
version = re.search(r'^VERSION = "([^"]+)"', core, re.M).group(1)
for rel in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
    v = json.loads((ROOT / rel).read_text(encoding="utf-8")).get("version")
    if v != version:
        errors.append(f"{rel}: version {v} differs from aadr_core.VERSION {version}")
mk = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
for p in mk.get("plugins", []):
    if p.get("version") != version:
        errors.append(f"marketplace.json: {p.get('name')} version {p.get('version')} differs from {version}")
print(f"version: {version}")

for e in errors:
    print("error: " + e, file=sys.stderr)
sys.exit(1 if errors else 0)
