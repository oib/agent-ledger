#!/usr/bin/env python3
"""Shared config + tea client for the agent-ledger harness.

Everything is driven by environment variables (see ledger.env.example):

  LEDGER_REPO        owner/name of the ledger repo on the forge, e.g. "oib/agent-ledger".
                     Default: parsed from `git remote get-url origin` of LEDGER_CHECKOUT.
  LEDGER_CHECKOUT    a git checkout of the product repo; `tea api` must run inside
                     some git checkout. Default: this file's repo root.
  LEDGER_GITEA_LOGIN optional `tea` login name for lane attribution (bot accounts).
  GITEA_DIRECT=1     opt into a direct (unproxied) tea login named "gitea-direct".

`tea()` posts to the Gitea REST API at /repos/<LEDGER_REPO>/... and retries through
nginx rate-limit 503s. Every caller must read writes back.
"""

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _default_checkout():
    d = os.path.dirname(HERE)
    while d != os.path.dirname(d):
        if os.path.isdir(os.path.join(d, ".git")) or os.path.isfile(os.path.join(d, ".git")):
            return d
        d = os.path.dirname(d)
    return HERE


CHECKOUT = os.environ.get("LEDGER_CHECKOUT") or _default_checkout()


def _repo_slug():
    slug = os.environ.get("LEDGER_REPO")
    if slug:
        return slug
    try:
        url = subprocess.run(
            ["git", "-C", CHECKOUT, "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except Exception:
        url = ""
    # https://host/owner/name.git | git@host:owner/name.git | http://host/owner/name
    tail = url.rstrip("/").removesuffix(".git").rsplit("/", 1)
    if len(tail) == 2 and tail[0]:
        owner = tail[0].rsplit("/", 1)[-1].rsplit(":", 1)[-1]
        if owner and tail[1]:
            return f"{owner}/{tail[1]}"
    sys.exit(
        "ledger_config: cannot determine LEDGER_REPO; set it in the environment "
        "(e.g. LEDGER_REPO=oib/agent-ledger) or run inside a checkout whose origin "
        "is the ledger repo"
    )


REPO_SLUG = _repo_slug()
API_PREFIX = f"/repos/{REPO_SLUG}"
GITEA_LOGIN = os.environ.get("LEDGER_GITEA_LOGIN")


def tea(path, method=None, data=None, timeout=30):
    """`tea api` against the ledger repo. Retries nginx 503 rate-limit pages.

    `path` may be repo-relative ('/issues/1') or a full API path
    ('/repos/o/r/issues/1'); both are normalized.
    """
    if path.startswith("/repos/") or path.startswith("http"):
        full = path
    else:
        full = API_PREFIX + (path if path.startswith("/") else "/" + path)
    cmd = ["tea", "api", full]
    if method:
        cmd += ["--method", method]
    if data is not None:
        cmd += ["--data", json.dumps(data)]
    if GITEA_LOGIN:
        cmd += ["--login", GITEA_LOGIN]
    elif os.environ.get("GITEA_DIRECT", "0") == "1":
        cmd += ["--login", "gitea-direct"]
    out = subprocess.CompletedProcess(cmd, 1, "", "")
    for attempt in (1, 2, 3, 4):
        out = subprocess.run(cmd, cwd=CHECKOUT, capture_output=True, text=True, timeout=timeout)
        txt = out.stdout.strip()
        if out.returncode == 0 and (not txt or txt[0] in "{["):
            break
        time.sleep(2 * attempt)
    txt = out.stdout.strip()
    if out.returncode != 0 or (txt and txt[0] not in "{["):
        sys.exit(f"tea {method or 'GET'} {full} failed: {(out.stdout + out.stderr).strip()[:300]}")
    return json.loads(txt) if txt else {}


def label_id(name):
    """Resolve a label name (e.g. 'state/ready') to its id; pages the whole list."""
    page = 1
    while True:
        got = tea(f"/labels?limit=50&page={page}")
        if not got:
            sys.exit(f"no such label: {name} (run tools/bootstrap_labels.py first?)")
        for lbl in got:
            if lbl["name"] == name:
                return lbl["id"]
        page += 1


def label_ids(names):
    return [label_id(n) for n in names]


def add_labels(issue, names):
    """Add labels by name; returns the label names now on the issue."""
    ids = label_ids(names)
    tea(f"/issues/{issue}/labels", "POST", {"labels": ids})
    return [l["name"] for l in tea(f"/issues/{issue}").get("labels", [])]


def drop_labels(issue, names):
    """Remove labels by name, one DELETE per label id."""
    have = {l["name"]: l["id"] for l in tea(f"/issues/{issue}").get("labels", [])}
    for n in names:
        if n in have:
            tea(f"/issues/{issue}/labels/{have[n]}", "DELETE")
