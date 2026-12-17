#!/usr/bin/env python3
"""board_digest.py — render the ledger board as a compact markdown digest.

  board_digest.py            print the digest to stdout
  board_digest.py --post N   overwrite issue N's body with the digest (the standing board issue)

Mechanical ground truth, regenerated from label state — no hand-composed narrative.
Run from cron; takes ~30s because of pagination rate limits.
"""
import collections
import datetime
import json
import subprocess
import sys
import time

import ledger_config
from ledger_config import tea

STATE_ORDER = ["state/needs-verify", "state/pin-gap", "state/working", "state/ready",
               "state/deploy-gated", "state/held", "state/verified"]


def open_issues(pages=20):
    out = []
    for page in range(1, pages + 1):
        batch = tea("/issues?state=open&type=issues&limit=50&page=%d" % page)
        out += batch
        if len(batch) < 50:
            break
        time.sleep(0.4)
    return out


GAME2_TOTAL = 83  # Game 2's fixed board size


def game2_open_scenarios():
    """Open Game-2 scenario rows via q-search (label filters are ignored by
    this Gitea version; the issue-search index is partial on old closed rows,
    so closed-count is derived as GAME2_TOTAL minus open instead)."""
    import re as _re
    out = []
    for page in range(1, 5):
        batch = tea("/issues?state=open&type=issues&q=SCENARIO&limit=50&page=%d" % page)
        for i in batch:
            if "mark/scenario" in [l["name"] for l in i["labels"]] and _re.search(r"SCENARIO-S?\d+", i["title"]):
                out.append(i)
        if len(batch) < 50:
            break
        time.sleep(0.4)
    return out


def labels_of(i):
    return [l["name"] for l in i.get("labels", [])]


def main():
    post_target = None
    if "--post" in sys.argv:
        post_target = int(sys.argv[sys.argv.index("--post") + 1])
    rows = open_issues()
    by_state = collections.defaultdict(list)
    scenarios_open = []
    for i in rows:
        ls = labels_of(i)
        if "mark/scenario" in ls:
            scenarios_open.append(i)
            continue
        st = next((s for s in STATE_ORDER if s in ls), None)
        if st:
            owner = next((l.split("/", 1)[1] for l in ls if l.startswith("owner/")), "?")
            by_state[st].append((i["number"], i["title"][:58], owner))

    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%MZ")
    out = ["<!-- board-digest: regenerated mechanically, do not edit by hand -->",
           f"## Board digest — {now}", ""]
    scen_open = game2_open_scenarios()
    def sname(t):
        import re as _re
        m = _re.search(r"SCENARIO-S?(\d+)", t["title"])
        return "S" + m.group(1) if m else "#" + str(t["number"])
    names = ", ".join(sorted((sname(t) for t in scen_open), key=lambda s: int(s[1:]) if s.startswith("S") else 0))
    n_closed = GAME2_TOTAL - len(scen_open)
    out.append(f"**Game 2 scenarios: {n_closed} closed / {len(scen_open)} open** (of {GAME2_TOTAL})"
               + (f" — open: {names}" if scen_open else ""))
    out.append("")
    for st in STATE_ORDER:
        rows_st = by_state.get(st, [])
        if not rows_st:
            continue
        out.append(f"### {st} — {len(rows_st)}")
        for num, title, owner in sorted(rows_st):
            out.append(f"- #{num} `{owner}` {title}")
        out.append("")
    if not any(by_state.values()):
        out.append("_no open non-scenario rows with state labels_")
    digest = "\n".join(out)
    if post_target:
        tea(f"/issues/{post_target}", method="PATCH", data={"body": digest})
        print(f"posted to #{post_target} ({len(digest)} chars)")
    else:
        print(digest)


if __name__ == "__main__":
    main()
