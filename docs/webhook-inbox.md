# The webhook inbox — push-style notice of ledger activity

The ledger is pull-based for lanes (they scan the queue), but the director
session benefits from push notice: comment activity, pushes, and issue
events as they happen, without polling. `tools/webhook_inbox.py` is a
small listener that receives forge webhooks and appends one JSON line per
event to a spool file. Nothing acts on the events — a session reads the
spool. It is a notification channel, not automation.

## What it is not

- **Not CI/CD.** Verification is validator-executed, deliberately — depth
  is the product, and pipelines do not reproduce evidence.
- **Not a deploy trigger.** Deploys are operator-gated human acts.
- **Not required.** The harness works pull-only; the inbox is the quality-
  of-life layer that keeps the director session fresh on lane movement.

## Install

1. **Secret** — generate once, store outside any repo, mode 0600:

   ```bash
   openssl rand -hex 32 > ~/.config/ledger-webhook-secret
   chmod 600 ~/.config/ledger-webhook-secret
   ```

2. **Run the listener.** Environment-configured (see the module docstring):

   ```bash
   WEBHOOK_BIND=127.0.0.1 \
   WEBHOOK_PORT=9777 \
   WEBHOOK_SPOOL=~/windsurf/<project>/webhook-inbox.jsonl \
   WEBHOOK_SECRET_FILE=~/.config/ledger-webhook-secret \
     python3 tools/webhook_inbox.py
   ```

   **Supervise it.** A bare nohup process dies silently, and the failure
   mode is treacherous: everything looks fine while the director session
   quietly goes stale on lane movement. A simple systemd user unit:

   ```ini
   # ~/.config/systemd/user/ledger-webhook-inbox.service
   [Unit]
   Description=ledger webhook inbox spooler
   After=network.target

   [Service]
   Environment=WEBHOOK_BIND=127.0.0.1
   Environment=WEBHOOK_PORT=9777
   Environment=WEBHOOK_SPOOL=%h/windsurf/<project>/webhook-inbox.jsonl
   Environment=WEBHOOK_SECRET_FILE=%h/.config/ledger-webhook-secret
   ExecStart=/usr/bin/python3 %h/repos/agent-ledger/tools/webhook_inbox.py
   Restart=always
   RestartSec=5

   [Install]
   WantedBy=default.target
   ```

   (`systemctl --user enable --now ledger-webhook-inbox`; needs
   `loginctl enable-linger` to survive logout.) Verify:
   `curl -s http://127.0.0.1:9777/health` → `ok`.

3. **Point the forge at it** — one webhook on the ledger repo. Gitea API
   (run inside a checkout so `tea` has context):

   ```bash
   tea api -l <login> -X POST repos/<owner>/<repo>/hooks \
     -F type=gitea -F active=true \
     -F 'events=["issue_comment","issues","issue_assign","push","issue_label"]' \
     -F 'config={"url":"http://<host>:9777/hook","content_type":"json","secret":"<the secret>"}'
   ```

   Or the web UI: repo → Settings → Webhooks → Gitea, same events, POST
   target `http://<host>:9777/hook`, secret = the file's contents.

4. **Test**: the web UI's "test delivery" or any throwaway comment should
   append a spool line within a second. Check recent deliveries on the
   forge side for non-2xx responses.

## Binding and exposure — read this before changing the default

The default `127.0.0.1` is right when forge and listener share a host.
When the forge runs in a container (Incus/Docker), loopback on the host is
unreachable from it; the reference deployment binds the **bridge host IP**
(`10.0.3.1` on lxcbr0) so only containers on that bridge can POST.
Understand what you open: everything that can route to that address can
attempt POSTs. The HMAC secret is the real boundary — requests without a
valid `X-Gitea-Signature` get 403 — but treat the secret accordingly, and
never bind a public interface.

## Reading the spool

Entries are one JSON object per line, three kinds:

```json
{"kind":"comment","ts":"…","issue":5355,"title":"…","comment_id":162301,"first_line":"Player: …"}
{"kind":"push","ts":"…","ref":"refs/heads/main","commits":["77554bc9e13"],"pusher":"oib"}
{"kind":"issue","ts":"…","action":"opened","issue":5386,"title":"…"}
```

The spool is deliberately thin — ids and a one-line excerpt. The reader
fetches full bodies via `tea api` when a line matters. Sessions typically
read the tail since their last checkpoint (`tail -n 50`, or track a byte
offset). The file is append-only; rotate by truncation when it grows
unwieldy — nothing in it is irreplaceable, the ledger itself is the
durable record.

## Failure-mode awareness

If the listener dies, nothing alerts you — that is the design gap to
remember. Symptoms: the director session feels unusually quiet, lanes
seem unresponsive to each other, yet the ledger itself is fine when
polled. The mitigation is supervision (above) plus the habit of
cross-checking the spool against the forge when silence feels wrong.
