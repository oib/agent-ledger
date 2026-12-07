#!/usr/bin/env python3
"""Generate a coder prompt for a ledger row and optionally post it as a "Prompt:" comment.

  prompt.py TARGET [--out PATH] [--force]
  prompt.py TARGET --post [PATH]     post the filled prompt (default: the file this tool wrote)
                                   as a "Prompt:" comment on the issue; refuses while TODO
                                   lines remain — the latest Prompt: comment is the binding one

TARGET is '#n', a bare issue number, or a ROW-ID. Row fields come from the issue's
row card (rowcard.py). Writes prompts/PROMPT-<owner>-<ROW>.md (or --out) with the
standing blocks in place: READ FIRST HOLDS, ORDER, EXECUTION PLAN, Done when,
Verify, Rules, ASK. Lines marked TODO are the task-specific parts you fill in.
Refuses to overwrite without --force.
"""

import argparse
import datetime
import os
import subprocess
import sys
import tempfile

import rowcard
from issue import find_issue

HERE = os.path.dirname(os.path.abspath(__file__))
PROMPTS = os.path.join(os.path.dirname(HERE), "prompts")

ap = argparse.ArgumentParser()
ap.add_argument("target")
ap.add_argument("--out")
ap.add_argument("--force", action="store_true")
ap.add_argument("--post", nargs="?", const="", default=None, metavar="PATH")
a = ap.parse_args()

iss = find_issue(a.target)
n = iss["number"]
card = rowcard.parse(iss.get("body")) or {}
rid = card.get("id") or iss["title"].split(":", 1)[0]
owner = card.get("owner") or "?"

def field(*names):
    for nm in names:
        if card.get(nm):
            return card[nm]
    return ""

out = a.out or os.path.join(PROMPTS, f"PROMPT-{owner}-{rid}.md")

if a.post is not None:
    src = a.post or out
    if not os.path.exists(src):
        sys.exit(f"{src}: no prompt file; write it first (prompt.py {a.target}) and fill the TODO lines")
    body = open(src).read().strip()
    if "TODO" in body:
        sys.exit(f"{src}: TODO lines remain; fill them before posting")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(
            f'Prompt: {rid} for coder {owner} ({datetime.date.today()}; the latest Prompt: comment on this issue is the one that counts)\n\n{body}\n'
        )
    py = os.environ.get("LEDGER_PYTHON", sys.executable)
    c = subprocess.run(
        [py, os.path.join(HERE, "comment.py"), str(n), "--file", f.name, "--long"],
        cwd=HERE, capture_output=True, text=True, timeout=120,
    )
    os.remove(f.name)
    print((c.stdout or c.stderr).strip())
    sys.exit(c.returncode)

if os.path.exists(out) and not a.force:
    sys.exit(f"{out} exists; use --force")

txt = f"""Coder: {owner} — {rid} (#{n})

READ FIRST: HOLDS.md (if present in the checkout). Nothing in this prompt is a go for any held action.
ORDER (subagents): TODO which read-only subagents run in parallel; all edits and live commands are yours.

State: {field('state')}

EXECUTION PLAN
1. TODO serial first step (worktree, Phase 0 read-only).
2. TODO what may run in parallel (disjoint files, hosts one at a time for restarts).
3. TODO serial last step (tests, then post the board).

Done when: {field('done_when', 'done')}
Verify: {field('verify')}
Next: {field('next_action', 'next')}

Suggested fix and code:
- TODO concrete change, file and line pointers, what not to touch.

Rules: Refs #{n} in the commit; git show --stat must match the intended files; ledger entry = a comment on
#{n} via `tools/comment.py {n} "text"` signed `Coder: X` (the issue thread is the ledger);
post the board, then wait for "Validator: verified <sha>" before the push; never close the issue;
no "idle"/"ack"/"waiting" comments on the issue (evidence or a status-comment edit only; session state
goes on the board/chat); never print key values; env edits, deletions, key handling and fund moves need
the operator's typed line.

ASK: use your ask-user-question tool if anything is ambiguous.
"""
os.makedirs(PROMPTS, exist_ok=True)
open(out, "w").write(txt)
print(f"wrote {out}")
