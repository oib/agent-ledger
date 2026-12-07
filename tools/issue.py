#!/usr/bin/env python3
"""Issue-ledger tools for a Gitea repo (the register IS the issue thread).

  issue.py open ROW-ID --title T [--next TEXT] [--owner O] [--label L ...] [--milestone N] [--dry-run]
                     mint an issue: row card + state/ready label; owner label only with --owner
  issue.py close TARGET [--comment TEXT | --result TEXT] [--dry-run]
                     validator close: comment, drop state/needs-verify, close, read back;
                     refuses while open dependencies remain
  issue.py queue     start-of-session view: needs-verify (age), riders, open rows by state
  issue.py brief TARGET   what a coder reads before working a row: holds, card, latest
                     Prompt: comment, status comment, last ledger entries
  issue.py rider ROW-ID TEXT [--area A]   open one rider issue; `riders [AREA]` lists open riders
  issue.py card TARGET    print the parsed row card for an issue

TARGET is '#n', a bare issue number, or a ROW-ID (resolved by scanning open issues'
cards and titles). Runs `tea api` inside LEDGER_CHECKOUT (tea needs a git checkout).
Every write is read back. See docs/issue-ledger.md for the rules.
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import time

import ledger_config
import rowcard
from ledger_config import API_PREFIX, tea, label_id, label_ids

HERE = os.path.dirname(os.path.abspath(__file__))

STATE_LABELS = ("state/ready", "state/held", "state/working", "state/needs-verify",
                "state/verified", "state/deploy-gated", "state/pin-gap")


def _holds_path():
    for cand in (
        os.environ.get("LEDGER_HOLDS"),
        os.path.join(ledger_config.CHECKOUT, "HOLDS.md"),
        os.path.join(os.path.dirname(ledger_config.CHECKOUT), "HOLDS.md"),
    ):
        if cand and os.path.exists(cand):
            return cand
    return None


def _open_issues(pages=20):
    """All open issues, paginated (cap pages*50)."""
    out = []
    for page in range(1, pages + 1):
        batch = tea(f"/issues?state=open&type=issues&limit=50&page={page}")
        out += batch
        if len(batch) < 50:
            break
        time.sleep(0.4)  # stay under typical nginx per-IP rate limits
    return out


def find_issue(target):
    """Resolve '#n', bare number, or ROW-ID to an issue dict."""
    t = str(target).lstrip("#")
    if t.isdigit():
        return tea(f"/issues/{int(t)}")
    # ROW-ID: match card id field or 'ROW-ID:' title prefix over open issues
    want = str(target)
    for i in _open_issues():
        if i.get("title", "").startswith(want + ":") or i.get("title", "").startswith(want + " "):
            return tea(f"/issues/{i['number']}")
        card = rowcard.parse(i.get("body"))
        if card and card.get("id") == want:
            return tea(f"/issues/{i['number']}")
    sys.exit(f"{target}: no open issue matches (closed rows are not resolved by ROW-ID; use #n)")


def mint(target, title, owner, nxt, labels, milestone, dry_run):
    """Create the issue with card + labels; returns the new issue number."""
    row = {
        "id": target,
        "title": title,
        "owner": owner or "",
        "kind": "work",
        "status": "open",
        "ready": True,
        "next_action": nxt or "",
        "state": "",
        "done_when": "",
        "verify": "",
    }
    names = list(dict.fromkeys(["state/ready"] + list(labels or [])))
    if owner:
        if owner not in rowcard.OWNERS:
            sys.exit(f"owner {owner!r} not in LEDGER_OWNERS={rowcard.OWNERS}; pass --owner only for a real lane")
        names.append(f"owner/{owner}")
    ids = label_ids(names)
    body = (
        f"Row: {target}\n\nProblem: {title}\n\n"
        "Evidence lives on this issue: the card below is the row. Comment with commit hash, repo position "
        "read before the ff, ff range; set `state/needs-verify`; do not close.\n\n" + rowcard.render(row) + "\n"
    )
    payload = {"title": f"{target}: {title[:110]}", "body": body, "labels": ids}
    if milestone:
        payload["milestone"] = milestone
    if dry_run:
        print(json.dumps({"title": payload["title"], "labels": names}, indent=2))
        return None
    iss = tea("/issues", "POST", payload)
    n = iss["number"]
    got = {l["id"] for l in tea(f"/issues/{n}").get("labels", [])}
    missing = set(ids) - got
    if missing:
        print(f"WARN labels not all applied on #{n}: wanted {names}, missing ids {sorted(missing)}", file=sys.stderr)
    print(f"opened #{n} for {target}: labels={sorted(names)}")
    return n


def cmd_open(a):
    mint(a.row, a.title, a.owner, a.next, a.label, a.milestone, a.dry_run)


def cmd_close(a):
    iss = find_issue(a.target)
    n = iss["number"]
    deps = tea(f"/issues/{n}/dependencies") or []
    open_deps = [d.get("number") for d in deps if isinstance(d, dict) and d.get("state") != "closed"]
    if open_deps:
        sys.exit(f"#{n} waits for open {', '.join('#' + str(x) for x in sorted(open_deps))}; close them first")
    if not (a.comment or a.result):
        sys.exit("close needs --comment TEXT or --result TEXT (the close comment is the record)")
    text = (a.comment or a.result).strip()
    if "\n" in text or len(text) > 300:
        sys.exit("close text must be one line, at most 300 characters")
    if a.dry_run:
        print(f"[dry-run] #{n}: would post comment, drop state/needs-verify, close")
        print(text)
        return
    tea(f"/issues/{n}/comments", "POST", {"body": f"Validator close {datetime.date.today()}. {text}"})
    have = {l["name"]: l["id"] for l in iss.get("labels", [])}
    for name, lid in have.items():
        if name.startswith("state/"):
            tea(f"/issues/{n}/labels/{lid}", "DELETE")
    tea(f"/issues/{n}", "PATCH", {"state": "closed"})
    back = tea(f"/issues/{n}")
    got = [l["name"] for l in back.get("labels", [])]
    ok = back.get("state") == "closed" and "state/needs-verify" not in got
    print(f"#{n}: state={back.get('state')} labels={got} -> {'OK' if ok else 'CHECK MANUALLY'}")
    sys.exit(0 if ok else 1)


def _age(ts):
    d = datetime.datetime.now(datetime.UTC) - datetime.datetime.fromisoformat(ts)
    h = d.total_seconds() / 3600
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.1f} d"


def cmd_queue(a):
    pace = 0.4
    nv = tea("/issues?state=open&labels=state/needs-verify&type=issues&limit=50")
    print(f"== needs-verify ({len(nv)}) - waiting for the validator")
    for i in sorted(nv, key=lambda i: i["updated_at"]):
        time.sleep(pace)
        since = i["updated_at"]
        for x in tea(f"/issues/{i['number']}/timeline"):
            if (
                x.get("type") == "label"
                and x.get("label", {}).get("name") in ("needs-verify", "state/needs-verify")
                and x.get("body") == "1"
            ):
                since = x["created_at"]
        print(f"  #{i['number']} waiting {_age(since)} | {i['title'][:70]}")
    rd = tea("/issues?state=open&labels=mark/rider&type=issues&limit=50")
    print(f"== open riders ({len(rd)})")
    for i in rd:
        print(f"  #{i['number']} {i['title'][:90]}")
    op = _open_issues()
    print(f"== open issues ({len(op)})")
    for i in op:
        states = ",".join(sorted(l["name"] for l in i.get("labels", []) if l["name"].startswith("state/")))
        owners = ",".join(sorted(l["name"] for l in i.get("labels", []) if l["name"].startswith("owner/")))
        print(f"  #{i['number']:5} {states or '-':28} {owners or '-':14} {i['title'][:70]}")


def cmd_brief(a):
    iss = find_issue(a.target)
    n = iss["number"]
    hp = _holds_path()
    if hp:
        import re

        holds = open(hp).read()
        m = re.search(r"## Binding now\n(.*?)\n## ", holds, re.S)
        print(f"=== HOLDS ({hp}; it overrides the prompt)\n{(m.group(1) if m else holds).strip()}\n")
    cs = tea(f"/issues/{n}/comments")
    card = rowcard.parse(iss.get("body"))
    labels = [l["name"] for l in iss.get("labels") or []]
    print(f"=== #{n} {iss.get('title')} [{iss.get('state')}] labels: {', '.join(labels) or '-'}")
    if card:
        for k in ("id", "owner", "state", "next_action", "done_when", "verify", "blocked_by", "gates", "decisions"):
            if card.get(k):
                print(f"{k}: {card[k]}")
    else:
        print("(no row card in the issue body)")
    prompts = [c for c in cs if c["body"].lstrip().startswith("Prompt:")]
    status = [c for c in cs if c["body"].lstrip().startswith("Status:")]
    ledger = [c for c in cs if c not in prompts and c not in status]
    print(
        "\n=== latest Prompt: comment"
        + (
            f" ({prompts[-1]['created_at'][:16]}, {len(prompts)} in total)\n{prompts[-1]['body'].strip()}"
            if prompts
            else ": none (the row card above is the brief)"
        )
    )
    if status:
        print(f"\n=== status comment\n{status[-1]['body'].strip()}")
    print(f"\n=== last ledger entries ({len(ledger)} in total)")
    for c in ledger[-5:]:
        print(f"--- {c['created_at'][:16]} (comment {c['id']})\n{c['body'].strip()[:700]}")
    print(
        '\n=== rules: ledger entries are comments here (tools/comment.py "text", signed Coder: X); '
        "Refs #n in commits; set state/needs-verify when done; never close the issue; push only after a "
        "Validator: verified comment; no keys, passwords or credential URLs in comments."
    )


def cmd_rider(a):
    iss = find_issue(a.row)
    rid = (rowcard.parse(iss.get("body")) or {}).get("id") or f"ISSUE-{iss['number']}"
    body = (
        f"Row: {rid}\n\nLeftover: {a.text}\n\n"
        "A rider is a named leftover from a closed row, too small to block it. It is picked up when this area "
        "next opens: the next prompt for the area lists open riders in Phase 0. The validator closes it after "
        "verifying the fix.\n"
    )
    new = tea("/issues", "POST", {
        "title": f"RIDER {a.area or rid}: {a.text[:110]}",
        "body": body,
        "labels": label_ids(["mark/rider"]),
    })
    print(f"rider #{new['number']} for {rid}")


def cmd_riders(a):
    items = tea("/issues?state=open&labels=mark/rider&type=issues&limit=50")
    for i in items:
        if a.area and a.area.lower() not in i["title"].lower():
            continue
        print(f"#{i['number']} {i['title']}")
    if not items:
        print("no open riders")


def cmd_card(a):
    iss = find_issue(a.target)
    card = rowcard.parse(iss.get("body"))
    if card is None:
        sys.exit(f"#{iss['number']}: no row card in the issue body")
    print(yaml_safe(card))


def yaml_safe(obj):
    import yaml

    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    o = sub.add_parser("open")
    o.add_argument("row")
    o.add_argument("--title", required=True)
    o.add_argument("--next")
    o.add_argument("--owner")
    o.add_argument("--label", action="append", help="extra label NAME (repeatable), e.g. mark/audit kind/bug")
    o.add_argument("--milestone", type=int)
    o.add_argument("--dry-run", action="store_true")
    o.set_defaults(fn=cmd_open)

    c = sub.add_parser("close")
    c.add_argument("target")
    c.add_argument("--comment")
    c.add_argument("--result", help="one-line result; prefixed with 'Validator close <date>.'")
    c.add_argument("--dry-run", action="store_true")
    c.set_defaults(fn=cmd_close)

    q = sub.add_parser("queue")
    q.set_defaults(fn=cmd_queue)

    b = sub.add_parser("brief")
    b.add_argument("target")
    b.set_defaults(fn=cmd_brief)

    r = sub.add_parser("rider")
    r.add_argument("row")
    r.add_argument("text")
    r.add_argument("--area")
    r.set_defaults(fn=cmd_rider)

    l = sub.add_parser("riders")
    l.add_argument("area", nargs="?")
    l.set_defaults(fn=cmd_riders)

    k = sub.add_parser("card")
    k.add_argument("target")
    k.set_defaults(fn=cmd_card)

    a = p.parse_args()
    a.fn(a)
