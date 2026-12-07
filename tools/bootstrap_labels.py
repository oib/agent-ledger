#!/usr/bin/env python3
"""Create the label taxonomy on a fresh ledger repo (idempotent).

  bootstrap_labels.py [--dry-run]

Creates every scope/item label in LABELS below via the Gitea API, skipping names
that already exist. Edit LABELS to match your project: `area/` and `env/` are
project-specific; the state/owner/kind/type/priority/mark scopes are the
workflow's spine and should stay.

Exclusivity (one label per scope on an issue) is a convention enforced by the
workflow rules and the tools — Gitea does not enforce it. The validator queue
marker is state/needs-verify; state/verified is set by the validator on a
verified verdict.
"""

import argparse
import sys

from ledger_config import API_PREFIX, tea

# scope color families (one color per scope, except priority/ which is per-level)
STATE = "#8250df"
OWNER = "#1f6feb"
KIND = "#5319e7"
TYPE = "#2980b9"
MARK = "#fbca04"
ENV = "#6f42c1"

LABELS = [
    # state/ — row lifecycle (exclusive)
    ("state/ready", STATE, "workable now"),
    ("state/held", STATE, "blocked / on hold"),
    ("state/working", STATE, "claimed by a lane"),
    ("state/needs-verify", STATE, "waiting for the validator"),
    ("state/verified", STATE, "validator stamped verified"),
    ("state/deploy-gated", STATE, "verified but not yet deployed"),
    ("state/pin-gap", STATE, "verification pinned to a sha gap"),
    # owner/ — lane ownership (exclusive; set at dispatch, not at minting)
    ("owner/A", OWNER, "coder lane A"),
    ("owner/B", OWNER, "coder lane B"),
    ("owner/C", OWNER, "coder lane C"),
    ("owner/operator", OWNER, "the human operator"),
    ("owner/player", OWNER, "scenario/player-reserved rows"),
    # priority/ — per-level colors
    ("priority/hotfix", "#c0392b", "drop everything"),
    ("priority/high", "#e74c3c", "high"),
    ("priority/normal", "#3d8f93", "normal"),
    ("priority/low", "#79ca42", "low"),
    # kind/ — nature of work (exclusive among bug/feature/refactor; security may combine)
    ("kind/bug", KIND, "defect"),
    ("kind/feature", KIND, "new capability"),
    ("kind/refactor", KIND, "no behavior change"),
    ("kind/security", KIND, "security finding (non-exclusive)"),
    # type/ — work-item hierarchy (exclusive)
    ("type/ticket", TYPE, "single work item"),
    ("type/epic", TYPE, "tracking epic"),
    ("type/subtask", TYPE, "sub-task of another row"),
    # env/ — environment (exclusive); EDIT for your sandboxes
    ("env/dev", ENV, "development environment"),
    ("env/staging", ENV, "staging environment"),
    ("env/prod", ENV, "production environment"),
    # mark/ — one-off markers/provenance (non-exclusive)
    ("mark/audit", MARK, "audit finding"),
    ("mark/incident", MARK, "incident row"),
    ("mark/rider", MARK, "named leftover from a closed row"),
    ("mark/reset", MARK, "reset-board row"),
    ("mark/scenario", MARK, "scenario play row (player-reserved: never state/*)"),
    # flow/ — routing hints (non-exclusive); premium-model = too hard for default lanes
    ("flow/premium-model", "#b60205", "route to a premium-tier model, not the standard lanes"),
]

# area/ labels are project-specific — add yours here, e.g. ("area/api", "#0e8a16", "api service")
AREA = "#0e8a16"
AREAS = [
    # ("area/backend", AREA, "backend services"),
]


def existing_names():
    names, page = set(), 1
    while True:
        got = tea(f"{API_PREFIX}/labels?limit=50&page={page}")
        names |= {l["name"] for l in got}
        if len(got) < 50:
            return names
        page += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    have = existing_names()
    wanted = [x for x in LABELS + AREAS if x[0] not in have]
    skipped = len(LABELS) + len(AREAS) - len(wanted)
    for name, color, desc in ([] if a.dry_run else wanted):
        tea(f"{API_PREFIX}/labels", "POST", {"name": name, "color": color, "description": desc})
        print(f"created {name}")
    if a.dry_run:
        for name, color, desc in wanted:
            print(f"would create {name} {color} — {desc}")
    else:
        # read-back: tea api can exit 0 on HTTP errors, so verify the final state
        missing = [n for n, _, _ in wanted if n not in existing_names()]
        for n in missing:
            print(f"WARN {n}: not present after create", file=sys.stderr)
        print(
            f"done: {len(wanted) - len(missing)} created, {skipped} already present"
            + (f", {len(missing)} FAILED" if missing else "")
        )
        return
    print(f"done: {len(wanted)} would create, {skipped} already present (dry-run)")


if __name__ == "__main__":
    main()
