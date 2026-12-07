#!/usr/bin/env python3
"""Minimal validator stamp: post `Validator: verified <sha> - <text>` on a ledger issue.

  verify.py TARGET SHA "what I read and ran" [--dry-run]

Closing is deliberately NOT automated here: after the stamp, the validator closes
with `issue.py close TARGET --result "..."` (or tea calls) once deploy evidence
exists. See docs/issue-ledger.md for the verified-push and close-loop rules.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.environ.get("LEDGER_PYTHON", sys.executable)

ap = argparse.ArgumentParser()
ap.add_argument("target")
ap.add_argument("sha")
ap.add_argument("text")
ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()

body = f"Validator: verified {a.sha} - {a.text}"
cmd = [PY, os.path.join(HERE, "comment.py"), a.target, body] + (["--dry-run"] if a.dry_run else [])
r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=120)
print((r.stdout or r.stderr).strip())
sys.exit(r.returncode)
