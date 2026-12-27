#!/usr/bin/env python3
"""Gitea webhook -> spool file for ledger-driven sessions.

The director session (and lanes, if they want push-style notice of row
activity) read the spool instead of polling the forge. One accepted event
appends one JSON line to the spool; entries carry ids and a one-line
excerpt only — the reader fetches full bodies via `tea api` itself.

Configuration is by environment:

  WEBHOOK_BIND       listen address (default 127.0.0.1). Bind a bridge /
                     LAN IP only when the forge runs in a container that
                     cannot reach loopback — and understand that everything
                     on that bridge can then POST. The HMAC secret is the
                     real boundary.
  WEBHOOK_PORT       listen port (default 9777)
  WEBHOOK_SPOOL      spool path (default ./webhook-inbox.jsonl)
  WEBHOOK_SECRET_FILE  file carrying the HMAC secret (required) — the same
                     value configured on the forge webhook. Permissions
                     0600, outside any repo.

Events handled: issue_comment created, issue opened/closed/reopened,
push. Everything else is accepted and dropped (204 either way — the forge
should never retry on our account).

See docs/webhook-inbox.md for the full install walkthrough.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BIND = os.environ.get("WEBHOOK_BIND", "127.0.0.1")
PORT = int(os.environ.get("WEBHOOK_PORT", "9777"))
SPOOL = os.environ.get("WEBHOOK_SPOOL", "webhook-inbox.jsonl")
SECRET_FILE = os.environ.get("WEBHOOK_SECRET_FILE", "")
if not SECRET_FILE:
    raise SystemExit("WEBHOOK_SECRET_FILE is required — see docs/webhook-inbox.md")

secret = open(SECRET_FILE, "rb").read().strip()


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path != "/hook":
            self.send_error(404)
            return
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        sig = self.headers.get("X-Gitea-Signature", "")
        if not hmac.compare_digest(hmac.new(secret, body, hashlib.sha256).hexdigest(), sig):
            self.send_error(403)
            return
        try:
            p = json.loads(body)
        except ValueError:
            self.send_error(400)
            return
        entry = None
        event = self.headers.get("X-Gitea-Event", "")
        if p.get("action") == "created" and p.get("comment") and p.get("issue"):
            c, i = p["comment"], p["issue"]
            entry = {
                "kind": "comment",
                "ts": c.get("updated_at") or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "issue": i.get("number"),
                "title": (i.get("title") or "")[:80],
                "comment_id": c.get("id"),
                "first_line": (c.get("body") or "").split("\n", 1)[0][:200],
            }
        elif event == "push" and p.get("ref"):
            entry = {
                "kind": "push",
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "ref": p["ref"],
                "commits": [str(c.get("id") or "")[:11] for c in p.get("commits") or []],
                "pusher": (p.get("pusher") or {}).get("login") or "",
            }
        elif p.get("action") in ("opened", "closed", "reopened") and p.get("issue") and not p.get("comment"):
            i = p["issue"]
            entry = {
                "kind": "issue",
                "ts": i.get("updated_at") or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "action": p["action"],
                "issue": i.get("number"),
                "title": (i.get("title") or "")[:80],
            }
        if entry is not None:
            with open(SPOOL, "a") as fh:
                fh.write(json.dumps(entry) + "\n")
        self.send_response(204)
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/health":
            body = b"ok\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def log_message(self, *args) -> None:  # quiet — the spool is the log
        pass


if __name__ == "__main__":
    ThreadingHTTPServer((BIND, PORT), Handler).serve_forever()
