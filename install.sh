#!/usr/bin/env sh
# Install the AADR skill folder for one or more agents.
#
#   ./install.sh                 Claude Code   (~/.claude/skills/aadr)
#   ./install.sh --codex         Codex         (~/.codex/skills/aadr)
#   ./install.sh --agents        shared folder (~/.agents/skills/aadr)
#   ./install.sh --all           all three
#   ./install.sh --link ...      symlink instead of copy (follows this checkout)
#   ./install.sh --dir PATH      any other skills folder
#
# An existing copy is replaced only when it was installed by this script.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
src="$here/skills/aadr"
mode=copy
targets=""

while [ $# -gt 0 ]; do
  case "$1" in
    --claude) targets="$targets $HOME/.claude/skills" ;;
    --codex) targets="$targets $HOME/.codex/skills" ;;
    --agents) targets="$targets $HOME/.agents/skills" ;;
    --all) targets="$targets $HOME/.claude/skills $HOME/.codex/skills $HOME/.agents/skills" ;;
    --link) mode=link ;;
    --dir) shift; targets="$targets $1" ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$targets" ] || targets="$HOME/.claude/skills"

for dir in $targets; do
  dest="$dir/aadr"
  mkdir -p "$dir"
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    if [ -L "$dest" ] || [ -f "$dest/.aadr-installed" ]; then
      rm -rf -- "$dest"
    else
      echo "skip: $dest exists and was not installed by this script" >&2
      continue
    fi
  fi
  if [ "$mode" = link ]; then
    ln -s "$src" "$dest"
  else
    cp -R "$src" "$dest"
    : > "$dest/.aadr-installed"
  fi
  echo "installed: $dest ($mode)"
done
echo "Restart your agent, then ask it to review a Markdown file with AADR."
