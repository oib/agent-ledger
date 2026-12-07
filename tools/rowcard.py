#!/usr/bin/env python3
"""Row card: a work item as a fenced YAML block in its Gitea issue body.

  rowcard.py ROW            print the card for ROW (needs tasks.json; --self-test uses fixtures)
  rowcard.py --self-test    parse(render(row)) == row round-trip + splice keeps outside text

The block sits between BEGIN and END markers. Text outside the markers is never
rewritten — coders and other sessions may have written it. The card carries every
field of the row except `issue` (the issue number is implicit: it IS the issue);
the owner/* and state/* labels carry owner and state for filtering.

Marker names are configurable for forks via ROWCARD_BEGIN/ROWCARD_END, but the
defaults are what bootstrap and docs assume.
"""

import json
import os
import sys

try:
    import yaml
except ImportError:
    sys.exit("rowcard.py needs PyYAML: pip install pyyaml (or use the project venv)")

HERE = os.path.dirname(os.path.abspath(__file__))
BEGIN = os.environ.get(
    "ROWCARD_BEGIN",
    "<!-- ledger-row:begin (written by ledger tooling; text outside this block is kept) -->",
)
END = os.environ.get("ROWCARD_END", "<!-- ledger-row:end -->")
OPEN, CLOSE = "```yaml\n", "\n```"
SKIP = ("issue",)

# Lane names a row card may carry in `owner:`. Configure with LEDGER_OWNERS="A,B,C"
# (comma separated); the default covers the common coder-lane + special lanes.
OWNERS = tuple(
    x.strip()
    for x in os.environ.get("LEDGER_OWNERS", "A,B,C,D,E,operator,player,director,validator").split(",")
    if x.strip()
)


def fields(row):
    return {k: v for k, v in row.items() if k not in SKIP}


def render(row):
    y = yaml.safe_dump(fields(row), sort_keys=False, allow_unicode=True, width=10**6, default_flow_style=False)
    return f"{BEGIN}\n{OPEN}{y.rstrip(chr(10))}{CLOSE}\n{END}"


def _span(body):
    """(start, end) of the whole block in body, or None; the first END after the first BEGIN closes it."""
    b = body.find(BEGIN)
    if b < 0:
        return None
    e = body.find(END, b)
    return (b, e + len(END)) if e >= 0 else None


def parse(body):
    """The row fields from an issue body, or None when it has no (well-formed) card."""
    body = (body or "").replace("\r\n", "\n")
    sp = _span(body)
    if not sp:
        return None
    inner = body[sp[0] + len(BEGIN) : sp[1] - len(END)].strip("\n")
    if not (inner.startswith(OPEN) and inner.endswith(CLOSE)):
        return None
    try:
        data = yaml.safe_load(inner[len(OPEN) : -len(CLOSE)])
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def diff(card, row):
    """Field names that differ between a parsed card and a row dict."""
    f = fields(row)
    return sorted(k for k in set(card) | set(f) if card.get(k) != f.get(k))


def splice(body, card):
    """Body with the card replaced (or appended); everything outside the block stays byte for byte."""
    body = (body or "").replace("\r\n", "\n")
    sp = _span(body)
    if sp:
        return body[: sp[0]] + card + body[sp[1] :]
    return (body.rstrip("\n") + "\n\n" if body.strip() else "") + card + "\n"


def card_for_issue(number):
    """Fetch issue `number` and return (issue_dict, parsed_card_or_None)."""
    import ledger_config

    iss = ledger_config.tea(f"/issues/{number}")
    return iss, parse(iss.get("body"))


def _fixture_rows():
    return [
        {
            "id": "TEST-1",
            "title": "sample row",
            "owner": "A",
            "kind": "bug",
            "status": "open",
            "ready": True,
            "next_action": "do the thing",
            "state": "",
            "done_when": "tests pass",
            "verify": "pytest",
            "priority": "normal",
            "note": "unicode: åäö — kept",
        },
        {"id": "TEST-2", "title": "minimal", "owner": "", "ready": False},
    ]


def self_test():
    bad = []
    for r in _fixture_rows():
        card = render(r)
        if parse(card) != fields(r):
            bad.append(f"{r['id']}: round trip differs")
        b1 = splice("Row: X\n\nfree text a coder wrote\n", card)
        if splice(b1, card) != b1 or not b1.startswith("Row: X\n\nfree text a coder wrote\n") or parse(b1) != fields(r):
            bad.append(f"{r['id']}: splice not idempotent or outside text changed")
    if parse("no card here") is not None or parse(BEGIN + "\nbroken\n" + END) is not None:
        bad.append("parse accepted a body without a well-formed card")
    print(f"self-test: {len(_fixture_rows())} fixture rows, {len(bad)} failure(s)")
    [print("  ", x) for x in bad]
    return not bad


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        sys.exit(0 if self_test() else 1)
    sys.exit(__doc__)
