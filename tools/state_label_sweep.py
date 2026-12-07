#!/usr/bin/env python3
"""Strip live state/* labels from closed issues.

A closed issue must not carry a live workflow state. state/verified and
state/deploy-gated are terminal markers and are never touched; every other
state/* label — plus the legacy bare "needs-verify" — is residue and gets
DELETEd. Idempotent: a second run finds nothing. --dry-run prints the plan.

  state_label_sweep.py [--dry-run]
"""

import sys

from ledger_config import label_id, tea

PRESERVED = {"state/verified", "state/deploy-gated"}
LIVE_STATES = {
    "state/needs-verify",
    "state/ready",
    "state/working",
    "state/held",
    "state/pin-gap",
    "needs-verify",  # legacy pre-state/ label, same residue class
}
DRY = "--dry-run" in sys.argv


def main():
    ids = {}
    for name in LIVE_STATES | PRESERVED:
        try:
            ids[name] = label_id(name)
        except SystemExit:
            pass  # label not present in this repo — skip it
    live_ids = {ids[n] for n in LIVE_STATES if n in ids}
    stripped = scanned = 0
    page = 1
    while True:
        batch = tea(f"/issues?state=closed&type=issues&limit=50&page={page}")
        if not batch:
            break
        scanned += len(batch)
        for iss in batch:
            live = [
                l["name"]
                for l in iss.get("labels") or []
                if l["id"] in live_ids
            ]
            if not live:
                continue
            stripped += len(live)
            tag = "would strip" if DRY else "stripped"
            print(f"#{iss['number']}: {tag} {', '.join(sorted(live))}")
            if not DRY:
                for l in iss["labels"]:
                    if l["id"] in live_ids:
                        tea(f"/issues/{iss['number']}/labels/{l['id']}", "DELETE")
        page += 1
        import time

        time.sleep(0.4)
    verb = "would strip" if DRY else "stripped"
    print(f"scanned {scanned} closed issues; {verb} {stripped} live state label(s)")


if __name__ == "__main__":
    main()
