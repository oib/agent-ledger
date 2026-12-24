#!/usr/bin/env python3
"""Validator stamp + atomic label flip: post `Validator: verified <sha> - <text>`
and transition state/needs-verify to state/verified in the same run.

  verify.py TARGET SHA "what I read and ran" [--dry-run]

The flip (LEDGER-VERIFY-LABEL-FLIP-1): a stamp without the flip used to leave
the row in state/needs-verify — manual flips were forgotten batch-wide twice,
inflating every lane's queue census. The stamp succeeding and the flip not
happening is now impossible without a nonzero exit: additive POST of the
state/verified id, per-label DELETE of the state/needs-verify id, then a
read-back that must show verified present and needs-verify gone. Label ids
are resolved by name from the repo's label list — never hardcoded, they are
deployment-specific. A row not in state/needs-verify (never claimed so, or
already verified) is a no-op with a note; a row carrying both labels heals
through the same path. Closing is deliberately NOT automated here: after the
stamp, the validator closes with `issue.py close TARGET --result "..."` (or
tea calls) once deploy evidence exists. See docs/issue-ledger.md for the
verified-push and close-loop rules.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.environ.get("LEDGER_PYTHON", sys.executable)

sys.path.insert(0, HERE)
import ledger_config  # noqa: E402


def transition_to_verified(target):
    """Flip state/needs-verify to state/verified, read-back verified.

    Returns the note line for the validator's console. No-op-with-note when
    the row is not in needs-verify. Exits nonzero (through ledger_config's
    tea error handling or the read-back gate) when the flip cannot complete —
    the stamp is already posted at that point, so a silent half-state is the
    one outcome that must be impossible.
    """
    names = [l["name"] for l in ledger_config.tea(f"/issues/{target}").get("labels", [])]
    if "state/needs-verify" not in names:
        state = next((n for n in names if n.startswith("state/")), "no state label")
        return f"#{target} not in state/needs-verify (carries {state}) — no label flip"
    ledger_config.add_labels(target, ["state/verified"])
    ledger_config.drop_labels(target, ["state/needs-verify"])
    after = [l["name"] for l in ledger_config.tea(f"/issues/{target}").get("labels", [])]
    if "state/verified" not in after or "state/needs-verify" in after:
        sys.exit(f"verify.py: label flip read-back failed for #{target}: labels now {after}")
    return f"#{target}: state/needs-verify -> state/verified (read-back verified)"


def main():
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
    if r.returncode != 0:
        sys.exit(r.returncode)
    if a.dry_run:
        print("(dry-run: label flip not attempted)")
        return
    print(transition_to_verified(a.target))


if __name__ == "__main__":
    main()
