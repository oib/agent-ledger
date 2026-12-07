#!/usr/bin/env python3
"""Post a comment on a ledger issue.

  comment.py TARGET "text" [--dry-run]        post the text, read the thread back, print the new comment id
  comment.py TARGET --file PATH [--dry-run]   same, text from a file
  comment.py TARGET "Status: ..." --status    edit the issue's one "Status:" comment (posts it the first time)
  --allow-hex                                  let a full 64-hex value through (a public tx/block hash, never a key)
  --long                                       required for >1500 chars; auto-chunks on blank lines into
                                             "(part i/n)" comments of <=1500 each

TARGET is '#n', a bare issue number, or a ROW-ID (resolved via issue.py find_issue).

Rules: no "idle"/"ack"/"waiting" comments (session state goes on the board/chat);
never keys, passwords or credential URLs; a comment over 1500 chars needs --long.
The issue thread is the ledger: entries are posted here, signed "Coder: X" /
"Validator:" / "Director:".
"""

import argparse
import re
import sys

from issue import find_issue  # noqa: E402
from ledger_config import tea  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("target")
ap.add_argument("text", nargs="?")
ap.add_argument("--file")
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--status", action="store_true")
ap.add_argument("--long", action="store_true")
ap.add_argument("--allow-hex", action="store_true")
a = ap.parse_args()
body = open(a.file).read().strip() if a.file else (a.text or "").strip()
if not body:
    sys.exit("no comment text")

if len(body) < 150 and re.search(r"\b(idle|ack|acked|waiting|standing by)\b", body, re.I):
    sys.exit("refused: idle/ack/waiting comments are noise; put session state on the board/chat")
if len(body) > 1500 and not a.long:
    sys.exit(f"refused: {len(body)} characters; summarize or split it (<= 1500 each), or pass --long")
if a.status and len(body) > 1500:
    sys.exit("status comments must be <= 1500 characters; post a normal comment for the long form")
if a.status and not body.startswith("Status:"):
    sys.exit('--status text must start with "Status:"')

# refuse anything that looks like a secret value
SECRET = [
    (r"PRIVATE_KEY\s*[=:]\s*(0x)?[0-9a-fA-F]{32,}", "a PRIVATE_KEY value"),
    (r'://[^/\s:@`\'"]+:[^/\s@`\'"]+@', "a URL with user:password"),
    (r'(?i)\bpass(word|wd)?\s*[=:]\s*[^\s`\'"<>]{6,}', "a password value"),
    (r"(?i)\b(token|secret|api_key)\s*[=:]\s*[A-Za-z0-9_\-]{16,}", "a token or secret value"),
]
PLACEHOLDER = re.compile(r"(?i)(://)?(user|<user>|\*+):(pass|password|<password>|\*+)@?$")
for pat, what in SECRET:
    if any(not PLACEHOLDER.search(m.group(0)) for m in re.finditer(pat, body)):
        sys.exit(f"refused: the text carries {what}; never post keys, passwords or credential URLs")
if not a.allow_hex and re.search(r"(?<![0-9a-fA-F])(0x)?[0-9a-fA-F]{64}(?![0-9a-fA-F])", body):
    sys.exit("refused: a full 64-hex value; shorten it to a prefix or pass --allow-hex if it is a public hash")


def split_parts(text, limit=1480):
    """Split on blank lines into <=limit chunks; hard-split oversized paragraphs."""
    parts, cur = [], ""
    for para in text.split("\n\n"):
        cand = para if not cur else cur + "\n\n" + para
        if len(cand) <= limit:
            cur = cand
            continue
        if cur:
            parts.append(cur)
        while len(para) > limit:
            parts.append(para[:limit])
            para = para[limit:]
        cur = para
    if cur:
        parts.append(cur)
    return parts


n = find_issue(a.target)["number"]
if a.dry_run:
    parts = split_parts(body)
    for i, part in enumerate(parts, 1):
        head = f"(part {i}/{len(parts)})\n" if len(parts) > 1 else ""
        print(f"would post on #{n}:\n{head}{part}\n---")
    sys.exit(0)
if a.status:
    old = [x for x in tea(f"/issues/{n}/comments") if x["body"].lstrip().startswith("Status:")]
    if old:
        c = tea(f"/issues/comments/{old[-1]['id']}", "PATCH", {"body": body})
        print(f"#{n}: status comment {c['id']} edited")
        sys.exit(0)
parts = split_parts(body) if len(body) > 1500 else [body]
ids = []
for i, part in enumerate(parts, 1):
    text = f"(part {i}/{len(parts)})\n{part}" if len(parts) > 1 else part
    c = tea(f"/issues/{n}/comments", "POST", {"body": text})
    last = tea(f"/issues/{n}/comments")[-1]
    ok = last["id"] == c["id"] and last["body"].strip() == text.strip()
    ids.append(c["id"])
    if not ok:
        print(f"#{n}: comment id {c['id']} CHECK MANUALLY (read-back differs)")
        sys.exit(1)
print(f"#{n}: comment id(s) {', '.join(map(str, ids))} OK ({len(parts)} part(s))")
sys.exit(0)
