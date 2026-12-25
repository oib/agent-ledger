#!/usr/bin/env python3
"""Auto-reopen guard for issues closed without validation.

  close_guard.py [--dry-run] [--since ISO] [--strict]

Looks at every ledger issue (one carrying a row card) closed since the guard's
cutoff (set on the first run, kept in .close_guard_state.json). A close is
accepted when, since the last reopen before it (or since the issue was opened),
the thread has a comment starting "Validator: verified", "Validator close" or
"Validator: withdrawn", or the issue carries the `state/verified` label.

Any other close is reverted: the issue is reopened with `state/needs-verify`,
a "Director:" comment on the issue says why, and an INC-UNVERIFIED-CLOSE-<n>
incident issue is minted (state/ready + mark/incident + kind/bug when those
labels exist). Issues without a row card are reported, never touched.

Because all lanes may share one forge account, Gitea cannot tell who closed;
the comment rule is the only signal, so the guard is deliberately strict about
the comment's first words.

Run it from cron/CI (e.g. every 10 min). --dry-run prints what it would do and
writes nothing; --since checks an earlier window (dry-run only). Liveness: if
the last completed run is older than ~35 min the guard logs a WARNING — a dead
guard is silent otherwise.
"""
import argparse
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import time

# Cron PATH may lack ~/.local/bin; fix it once so every child `tea` resolves.
os.environ["PATH"] = os.path.expanduser("~/.local/bin") + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ledger_config  # noqa: E402
import rowcard  # noqa: E402
from ledger_config import API_PREFIX, tea  # noqa: E402

PY = os.environ.get("LEDGER_PYTHON", sys.executable)
STATE = os.path.join(HERE, ".close_guard_state.json")
LOG = os.path.join(HERE, "close_guard.log")
ACCEPT = re.compile(
    r"^(?:\(part \d+/\d+\)\s+)?(Validator: verified\b|Validator:? close\b|Validator: withdrawn\b)"
)  # chunked comments carry the stamp after the (part i/n) prefix

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--since")
ap.add_argument("--strict", action="store_true")
a = ap.parse_args()
if a.since and not a.dry_run:
    sys.exit("--since only with --dry-run (the live cutoff lives in .close_guard_state.json)")

lock = open(os.path.join(HERE, ".close_guard.lock"), "w")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(0)  # a previous run is still going


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def log(msg):
    line = f'{now().astimezone().strftime("%d %b %H:%M:%S")} {msg}'
    print(line)
    if not a.dry_run:
        with open(LOG, "a") as f:
            f.write(line + "\n")


def api(path, method="GET", data=None):
    return tea(path, method, data, timeout=60)


def ts(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


state = json.load(open(STATE)) if os.path.exists(STATE) else {}
if a.since:
    cutoff = ts(a.since)
elif "cutoff" in state:
    cutoff = ts(state["cutoff"])
else:
    cutoff = now()
    state = {"cutoff": cutoff.isoformat(), "checked": {}}
    if not a.dry_run:
        json.dump(state, open(STATE, "w"), indent=1)
    log(f"cutoff set to {cutoff.isoformat()}; closes before it are not checked")

last = state.get("last_run")
if last:
    age = (now() - ts(last)).total_seconds()
    if age > 35 * 60:
        log(f"WARNING: last completed run was {last} ({int(age // 60)} min ago); the guard may be dead")

checked = state.setdefault("checked", {})

closed, page = [], 1
since = cutoff.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
while True:
    batch = api(f"{API_PREFIX}/issues?state=closed&type=issues&since={since}&limit=50&page={page}")
    closed += batch
    if len(batch) < 50:
        break
    page += 1
    time.sleep(0.4)


_label_cache = {}


def label_id_or_none(name):
    if name not in _label_cache:
        try:
            _label_cache[name] = ledger_config.label_id(name)
        except SystemExit:
            _label_cache[name] = None
    return _label_cache[name]


NEEDS_VERIFY_ID = label_id_or_none("state/needs-verify")

misses = 0
for iss in sorted(closed, key=lambda i: i["number"]):
    n, closed_at = iss["number"], iss.get("closed_at")
    if not closed_at or ts(closed_at) < cutoff or checked.get(str(n)) == closed_at:
        continue
    if rowcard.parse(iss.get("body")) is None:
        log(f"#{n} closed {closed_at} has no row card: reported only")
        checked[str(n)] = closed_at
        continue
    events, page = [], 1
    while True:
        batch = api(f"{API_PREFIX}/issues/{n}/timeline?limit=50&page={page}")
        events += batch
        if len(batch) < 50:
            break
        page += 1
        time.sleep(0.4)
    close_t = ts(closed_at)
    reopens = [ts(e["created_at"]) for e in events if e and e.get("type") == "reopen" and ts(e["created_at"]) <= close_t]
    since_t = max(reopens) if reopens else ts(iss["created_at"])
    ok = any(l.get("name") == "state/verified" for l in iss.get("labels") or []) or any(
        e and e.get("type") == "comment" and ts(e["created_at"]) >= since_t and ACCEPT.match((e.get("body") or "").lstrip())
        for e in events
    )
    if ok:
        checked[str(n)] = closed_at
        continue

    misses += 1
    when = close_t.astimezone().strftime("%d %b %Y %H:%M:%S %Z")
    log(
        f"#{n} closed {when} with no Validator: verified/close/withdrawn comment or state/verified label"
        f" since {since_t.isoformat()}"
        + (" (dry-run: would reopen)" if a.dry_run else ": reopening")
    )
    if a.dry_run:
        continue
    api(f"{API_PREFIX}/issues/{n}", "PATCH", {"state": "open"})
    if NEEDS_VERIFY_ID is not None:
        api(f"{API_PREFIX}/issues/{n}/labels", "POST", {"labels": [NEEDS_VERIFY_ID]})
    back = api(f"{API_PREFIX}/issues/{n}")
    if back.get("state") != "open":
        log(f"#{n}: reopen did not read back (state {back.get('state')}); left for the next run")
        continue
    inc = f"INC-UNVERIFIED-CLOSE-{n}"
    comment = (
        f'Director: auto-reopened by close_guard. This issue was closed {when} with no comment starting '
        f'"Validator: verified", "Validator close" or "Validator: withdrawn" since it was last opened. '
        f"Coders never close issues; the validator closes after \"Validator: verified <sha>\". "
        f"state/needs-verify is set and the close is logged as {inc}. If this close was meant (an operator "
        f'ruling, a duplicate), the validator records it with a Validator: comment and closes again; the '
        f"guard then accepts it."
    )
    api(f"{API_PREFIX}/issues/{n}/comments", "POST", {"body": comment})
    log(f"#{n} comment: posted on issue")
    # Mint the incident issue; skip labels that do not exist in this repo.
    inc_labels = [i for i in (label_id_or_none(x) for x in ("state/ready", "mark/incident", "kind/bug")) if i]
    try:
        mint = api(
            f"{API_PREFIX}/issues",
            "POST",
            {
                "title": f"{inc}: #{n} closed with no Validator verification (auto-reopened by close_guard)",
                "body": (
                    f"Row: {inc}\n\nProblem: issue #{n} was closed on {when} with no Validator verification; "
                    "close_guard reopened it and set state/needs-verify.\n\n"
                    "Done when: the work on the linked issue is verified and closed, or a fix-forward row exists.\n\n"
                    + rowcard.render(
                        {
                            "id": inc,
                            "title": f"#{n} closed with no Validator verification",
                            "kind": "bug",
                            "status": "open",
                            "ready": True,
                            "next_action": f"Validator: verify the work on #{n}; on failure, a fix-forward row",
                            "state": "",
                            "done_when": f"#{n} closed after a Validator: verified comment",
                            "verify": f"the #{n} thread carries \"Validator: verified <sha>\"",
                        }
                    )
                ),
                "labels": inc_labels,
            },
        )
        log(f"#{n} incident {inc}: minted #{mint.get('number')}")
    except SystemExit as e:
        log(f"#{n} incident {inc}: mint failed ({e})")

if not a.dry_run:
    state["last_run"] = now().isoformat()
    json.dump(state, open(STATE, "w"), indent=1)
if a.dry_run or misses:
    print(
        f"close_guard: {len(closed)} closed issue(s) updated since {cutoff.isoformat()}, {misses} unvalidated close(s)"
        + (" (dry-run)" if a.dry_run else "")
    )
sys.exit(1 if (a.strict and misses) else 0)
