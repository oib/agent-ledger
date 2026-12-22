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
import re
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


def _issues(state="open", pages=20):
    """All issues in a state, paginated (cap pages*50)."""
    out = []
    for page in range(1, pages + 1):
        batch = tea(f"/issues?state={state}&type=issues&limit=50&page={page}")
        out += batch
        if len(batch) < 50:
            break
        time.sleep(0.4)  # stay under typical nginx per-IP rate limits
    return out


def _open_issues(pages=20):
    return _issues("open", pages)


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



STOPWORDS = frozenset(
    "the a an and or of to in on for with without when after before is are was were be been "
    "not no never does do did has have had fails fail failure broken wrong incorrect bug fix "
    "row problem issue sandbox test drill fuzz mesh cli mcp"
    .split()
)


def keywords(text, cap=4):
    """Distinctive tokens from a title: row-id fragments and long words, stopword-free.

    Candidates are ranked longest-first — longer tokens are rarer and carry
    more signal than short common words ("finish", "order"), which is the
    ranking the docstring always claimed but the first-cap implementation
    did not deliver."""
    toks = re.findall(r"[A-Za-z][A-Za-z0-9]{3,}", text)
    out = []
    for t in toks:
        tl = t.lower().strip("-_")
        if tl in STOPWORDS or tl.isdigit():
            continue
        # prefer row-id style fragments (NONCE, ESCROW) in order of rarity: longest first
        out.append(tl)
    seen, res = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            res.append(t)
    res.sort(key=lambda t: -len(t))  # stable: equal lengths keep text order
    return res[:cap]


# Standing auto-regenerated rows whose bodies mention every topic on the
# board — they match nearly every keyword query and would top every result
# set. #4834 BOARD-DIGEST is the known instance; match on the title prefix
# or the body marker so a renamed digest still excludes.
DIGEST_TITLE_PREFIXES = ("BOARD-DIGEST",)
DIGEST_BODY_MARKERS = ("board-digest:",)

# The auto-generated section itself. It sits inside body[:600] on mint-format
# rows, so without stripping it a row's own Related list would feed keyword
# matches for every later search — derived data generating derived data.
RELATED_SECTION_RE = re.compile(
    r"## Related rows \(auto-searched at mint\)\n(?:- #\d+ \(\w+\)[^\n]*\n)+\n?"
)


def _is_digest_row(issue):
    title = (issue.get("title") or "").upper()
    if any(title.startswith(p) for p in DIGEST_TITLE_PREFIXES):
        return True
    body_head = (issue.get("body") or "")[:300]
    return any(m in body_head for m in DIGEST_BODY_MARKERS)


def search_related(text, exclude=None, per_kw=6, cache=None, pace=0.0):
    """Search open+closed issues related to TEXT; returns ranked list of dicts.

    Queries the forge per distinctive keyword (state=all) and ranks hits by
    match strength: title matches weigh 3x body-snippet matches, and a hit
    must show a title match or at least two distinct keyword hits — one
    body-only keyword is noise (the v1 weak-hit class). Digest-class rows
    are excluded outright, and candidates' own auto-generated Related
    sections are stripped before matching so the net cannot feed on its
    own output. Closed rows count equal — recurrences are the
    point of the net. ``cache`` (optional dict) memoizes keyword -> forge
    batch so batch callers (netscan) don't re-query shared keywords; failed
    queries are not cached. ``pace`` sleeps after each uncached query for
    rate-limit-sensitive batch runs."""
    kws = keywords(text)
    if not kws:
        return []
    hits = {}
    for kw in kws:
        if cache is not None and kw in cache:
            batch = cache[kw]
        else:
            try:
                batch = tea(f"/issues?state=all&type=issues&q={kw}&limit={per_kw}")
            except SystemExit:
                batch = []
            else:
                if cache is not None:
                    cache[kw] = batch
            if pace:
                time.sleep(pace)
        for i in batch or []:
            n = i.get("number")
            if not n or (exclude and n in exclude) or _is_digest_row(i):
                continue
            title_l = (i.get("title") or "").lower()
            body_l = RELATED_SECTION_RE.sub("", i.get("body") or "")[:600].lower()
            entry = hits.setdefault(n, {"issue": i, "title_kws": set(), "body_kws": set()})
            # count only keywords actually present in this issue (the forge q may be fuzzy)
            entry["title_kws"] |= {k for k in kws if k in title_l}
            entry["body_kws"] |= {k for k in kws if k in body_l}
    scored = []
    for h in hits.values():
        allk = h["title_kws"] | h["body_kws"]
        if not allk:
            continue
        if not h["title_kws"] and len(allk) < 2:
            continue
        body_only = allk - h["title_kws"]
        score = 3 * len(h["title_kws"]) + len(body_only)
        scored.append((score, len(allk), h))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]["issue"]["number"]))
    return [
        {
            "number": h["issue"]["number"],
            "state": h["issue"].get("state"),
            "title": h["issue"].get("title", "")[:90],
            "kw": sorted(h["title_kws"] | h["body_kws"]),
        }
        for _s, _c, h in scored
    ]


def mint(target, title, owner, nxt, labels, milestone, dry_run, related=True):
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
    rel_section = ""
    rel_hits = []
    if related:
        rel_hits = search_related(f"{target} {title}")
    if rel_hits:
        lines = ["## Related rows (auto-searched at mint)"]
        for h in rel_hits[:6]:
            lines.append(f"- #{h['number']} ({h['state']}) {h['title']}")
        lines.append("")
        rel_section = "\n".join(lines) + "\n"
    body = (
        f"Row: {target}\n\nProblem: {title}\n\n" + rel_section +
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
    if rel_hits:
        print("related: " + ", ".join(f"#{h['number']}({h['state']})" for h in rel_hits[:6]))
    return n


def cmd_open(a):
    mint(a.row, a.title, a.owner, a.next, a.label, a.milestone, a.dry_run)



def cmd_related(a):
    for h in search_related(a.text)[: a.limit]:
        print(f"#{h['number']} ({h['state']}) [{','.join(h['kw'])}] {h['title']}")


def cmd_netscan(a):
    """Backfill or refresh the auto 'Related rows' section on existing issues.

    Default dry-run: prints what would change. --apply writes. The section is
    idempotent: an existing auto-generated block is replaced, never duplicated.
    Self-references and digest-class rows are excluded from results; rows with
    no qualifying hits are skipped untouched. --prune additionally strips the
    auto-section from rows that no longer produce hits (review the dry-run
    first). A shared keyword cache plus --pace keeps the state=all backfill
    under the forge rate limit; --offset/--limit/--pages allow manual
    batching of long runs."""
    issues = _issues(a.state, a.pages)
    if a.offset:
        issues = issues[a.offset:]
    if a.limit is not None:
        issues = issues[: a.limit]
    total = len(issues)
    cache = {}
    changed = pruned = 0
    pat = RELATED_SECTION_RE
    marker = "Evidence lives on this issue"
    for idx, i in enumerate(issues, 1):
        n = i["number"]
        body = i.get("body") or ""
        hits = search_related(i.get("title", ""), exclude={n}, cache=cache, pace=0.4)
        has_section = bool(pat.search(body))
        if not hits:
            # skip empty results; --prune is the deliberate strip pass
            if not (a.prune and has_section):
                continue
            new = re.sub(r"\n{3,}", "\n\n", pat.sub("", body))
            if new == body:
                continue
            print(f"#{n} prune: (no hits)")
            pruned += 1
        else:
            lines = ["## Related rows (auto-searched at mint)"]
            for h in hits[:6]:
                lines.append(f"- #{h['number']} ({h['state']}) {h['title']}")
            section = "\n".join(lines) + "\n"
            if has_section:
                new = pat.sub(section, body)
                if new == body:
                    continue
                action = "refresh"
            elif marker in body:
                new = body.replace(marker, section + "\n" + marker, 1)
                action = "insert"
            else:
                new = body.rstrip() + "\n\n" + section
                action = "insert"
            print(f"#{n} {action}: " + ", ".join(f"#{h['number']}" for h in hits[:6]))
            changed += 1
        if a.apply:
            tea(f"/issues/{n}", "PATCH", {"body": new})
            time.sleep(0.4)
        if idx % 100 == 0:
            print(f"… scanned {idx}/{total} ({changed} sections, {pruned} pruned)", file=sys.stderr)
    verb = "updated" if a.apply else "would update"
    print(f"{changed + pruned} rows {verb} ({changed} sections, {pruned} pruned)")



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


# --- LEDGER-CLAIM-RACE-1 (aitbc#4596) -------------------------------------
# Claim decision logic is pure so the staged tests can drive it without a
# forge: decide_claim(labels, lane) -> (ok, reason). Writes are additive
# POST + per-label DELETE only — never a whole-set replace.

POST_CLAIM_STATES = ("state/needs-verify", "state/verified", "state/deploy-gated")


def decide_claim(labels, lane):
    """Pure claim verdict. Returns (ok, reason, plan) where plan lists the
    writes as ('add'|'drop', name). Refuses when the row is owned by another
    lane, already being worked, in a post-claim state, or player/operator
    reserved in a way the intake rule does not cover."""
    owners = sorted(l for l in labels if l.startswith("owner/"))
    states = sorted(l for l in labels if l.startswith("state/"))
    mine = f"owner/{lane}"
    if "mark/scenario" in labels:
        return False, "mark/scenario rows are player-reserved and never pickable", []
    for st in POST_CLAIM_STATES:
        if st in states:
            return False, f"row is in post-claim state {st} — a claim write would evict it (stomp)", []
    plan = []
    foreign_owners = [o for o in owners if o != mine]
    if "state/working" in states:
        if mine in owners and not foreign_owners:
            return True, "already claimed by this lane (idempotent)", []
        who = ",".join(foreign_owners) or "no owner/ label"
        return False, f"state/working already present ({who}) — claimed elsewhere", []
    blocking = [o for o in foreign_owners if o != "owner/player"]
    if blocking:
        return False, f"owned by {','.join(blocking)} — not this lane's row", []
    if not owners or "owner/player" in owners:
        plan.append(("add", mine))
        if "owner/player" in owners:
            plan.append(("drop", "owner/player"))
    plan.append(("add", "state/working"))
    for st in states:
        if st != "state/working":
            plan.append(("drop", st))
    return True, "claimable", plan


def cmd_claim(a):
    iss = find_issue(a.target)
    n = iss["number"]
    labels = [l["name"] for l in iss.get("labels") or []]
    ok, reason, plan = decide_claim(labels, a.lane)
    if not ok:
        sys.exit(f"#{n}: claim REFUSED — {reason}")
    if not plan:
        print(f"#{n}: {reason}")
        return
    if a.dry_run:
        print(f"[dry-run] #{n}: {reason}; writes: {plan}")
        return
    adds = [name for op, name in plan if op == "add"]
    drops = [name for op, name in plan if op == "drop"]
    if adds:
        ledger_config.add_labels(n, adds)
    if drops:
        ledger_config.drop_labels(n, drops)
    back = tea(f"/issues/{n}")
    got = [l["name"] for l in back.get("labels") or []]
    missing = [x for x in adds if x not in got]
    remaining = [x for x in drops if x in got]
    if missing or remaining:
        sys.exit(f"#{n}: claim write NOT clean on read-back — missing {missing}, still present {remaining}; labels now {got}")
    print(f"#{n}: claimed for owner/{a.lane} — labels {sorted(got)}")


def _parse_created(issue):
    ts = issue.get("created_at", "")
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return datetime.datetime.now(datetime.UTC)


def pick_scan_rows(queues, now=None, cooling_off_s=1800):
    """Order + filter the pick scan: flow/needs-rework first, then
    state/pin-gap, then state/ready, each priority-ordered within the
    group (operator rule 2026-12-22). `queues` is a list of (label, issues)
    for flow/needs-rework, state/ready, state/pin-gap. Operator rule
    2026-12-16 (supersedes the aitbc#4596 cooling-off): unowned rows are
    NEVER pick-scan claimable — assignment is the director's call by
    reasoning tier; unowned rows surface separately as awaiting-dispatch.
    The cooling_off_s parameter is retained for signature compatibility
    and ignored."""
    now = now or datetime.datetime.now(datetime.UTC)
    rows = []
    seen = set()
    for label, issues in queues:
        for i in issues:
            if i["number"] in seen:
                continue
            seen.add(i["number"])
            names = [l["name"] for l in i.get("labels") or []]
            if "mark/scenario" in names:
                continue
            owners = [x for x in names if x.startswith("owner/")]
            age = (now - _parse_created(i)).total_seconds()
            if not owners:
                continue  # director-assigns; never lane free game (2026-12-16)
            pri = next((x.split("/", 1)[1] for x in names if x.startswith("priority/")), "normal")
            rows.append({
                "number": i["number"],
                "title": i.get("title", ""),
                "rework": "flow/needs-rework" in names,
                "pingap": "state/pin-gap" in names,
                "priority": pri,
                "owners": owners,
                "age_s": age,
            })
    rank_pri = {"hotfix": 0, "high": 1, "normal": 2, "low": 3}
    # Operator rule 2026-12-22: flow/needs-rework and state/pin-gap rows both
    # outrank fresh state/ready work — a bounced fix is half-done and a pin
    # gap is unclosed verification debt; both only grow colder. Detection
    # reads the row's own labels, not queue membership, so a row carrying
    # both flow/needs-rework and state/pin-gap ranks as rework regardless
    # of which scan queue surfaced it.
    rows.sort(key=lambda r: (not r["rework"], not r["pingap"], rank_pri.get(r["priority"], 2), r["number"]))
    return rows


def cmd_pick_scan(a):
    cooling = float(os.environ.get("LEDGER_PICK_COOLING_OFF_SECONDS", "1800"))
    queues = [
        ("flow/needs-rework", tea("/issues?state=open&labels=flow/needs-rework&type=issues&limit=50")),
        ("state/ready", tea("/issues?state=open&labels=state/ready&type=issues&limit=50")),
        ("state/pin-gap", tea("/issues?state=open&labels=state/pin-gap&type=issues&limit=50")),
    ]
    rows = pick_scan_rows(queues, cooling_off_s=cooling)
    if not rows:
        print("pick scan: queue empty")
        return
    for r in rows:
        tag = "REWORK" if r["rework"] else "PINGAP" if r["pingap"] else r["priority"]
        owner = ",".join(r["owners"]) or "unowned"
        print(f"#{r['number']} [{tag}] {owner} — {r['title'][:90]}")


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

    ns = sub.add_parser("netscan")
    ns.add_argument("--apply", action="store_true")
    ns.add_argument("--state", default="open", choices=["open", "all"])
    ns.add_argument("--prune", action="store_true",
                    help="also strip the auto-section from rows that no longer produce hits")
    ns.add_argument("--offset", type=int, default=0, help="skip the first N issues (batching)")
    ns.add_argument("--limit", type=int, default=None, help="scan at most N issues (batching)")
    ns.add_argument("--pages", type=int, default=120,
                    help="max list pages to fetch (50 rows/page; 120 covers ~6000 issues)")
    ns.set_defaults(fn=cmd_netscan)
    r2 = sub.add_parser("related")
    r2.add_argument("text")
    r2.add_argument("--limit", type=int, default=8)
    r2.set_defaults(fn=cmd_related)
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

    cl = sub.add_parser("claim", help="guarded row claim: read-before-write, conflict-errors instead of stomping")
    cl.add_argument("target")
    cl.add_argument("--lane", required=True, help="claiming lane letter, e.g. A")
    cl.add_argument("--dry-run", action="store_true")
    cl.set_defaults(fn=cmd_claim)

    ps = sub.add_parser("pick-scan", help="ordered pick queue with cooling-off for fresh unowned rows")
    ps.set_defaults(fn=cmd_pick_scan)

    a = p.parse_args()
    a.fn(a)
