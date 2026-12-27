#!/usr/bin/env bash
# Install the agent-ledger workflow skills shipped in this repository into an agent's
# skills directory, so any lane session bootstraps the ledger workflow knowledge.
#
# Usage:
#   skills/install.sh [--target DIR] [--copy] [--force] [--check]
#
# Options:
#   --target DIR   Skills destination. Default: ~/.config/devin/skills
#                  (Devin global skills). Other agents read the same
#                  SKILL.md layout from .agents/skills, .devin/skills,
#                  .windsurf/skills, .claude/skills — point --target at
#                  whichever your agent scans.
#   --copy         Copy files instead of symlinking (default: symlink, so
#                  repo edits propagate without reinstalling).
#   --force        Replace existing skill directories of the same name.
#   --check        Print what would be installed and exit.
#
# Existing skills with the same name are skipped unless --force is given —
# the installer never clobbers a skill it did not create.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

TARGET="${XDG_CONFIG_HOME:-$HOME/.config}/devin/skills"
MODE="link"
FORCE=0
CHECK=0

while [ $# -gt 0 ]; do
    case "$1" in
        --target) TARGET="$2"; shift 2 ;;
        --copy) MODE="copy"; shift ;;
        --force) FORCE=1; shift ;;
        --check) CHECK=1; shift ;;
        -h|--help) sed -n '2,25p' "$0"; exit 0 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
done

installed=0
skipped=0
failed=0

for skill_dir in "$SCRIPT_DIR"/*/; do
    name="$(basename "$skill_dir")"
    [ -f "$skill_dir/SKILL.md" ] || continue
    dest="$TARGET/$name"

    if [ -e "$dest" ] || [ -L "$dest" ]; then
        if [ "$FORCE" -eq 1 ]; then
            rm -rf "$dest"
        else
            echo "skip  $name (exists at $dest; use --force to replace)"
            skipped=$((skipped + 1))
            continue
        fi
    fi

    if [ "$CHECK" -eq 1 ]; then
        echo "would install $name -> $dest ($MODE)"
        installed=$((installed + 1))
        continue
    fi

    mkdir -p "$TARGET"
    if [ "$MODE" = "link" ]; then
        ln -s "$skill_dir" "$dest"
    else
        mkdir -p "$dest"
        # Copy the whole skill directory — SKILL.md plus any references/
        # detail files the routing layer points at (#4854).
        cp -r "$skill_dir/." "$dest/"
    fi
    echo "installed $name -> $dest"
    installed=$((installed + 1))
done

echo
echo "done: $installed installed, $skipped skipped, $failed failed (target: $TARGET)"
[ "$failed" -eq 0 ]
