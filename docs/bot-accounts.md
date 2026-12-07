# Lane bot accounts

Every ledger-writing lane should post as its own forge account so the audit
trail attributes each write (`Coder: A` comments record as `aitbc-coder-a`,
not a shared user). This guide creates the bot users on your Gitea, mints
scoped tokens, grants repo access, and registers `tea` logins on each lane
host. Commands run **on the Gitea host** unless noted.

The account set below mirrors the proven production layout; rename the
prefix (`aitbc-`) to whatever fits your project.

## 1. Create the bot users

Gitea 1.23+ supports bot-type users. On the Gitea host, as the `git` user
(the CLI refuses root):

```bash
sudo -u git /usr/local/bin/gitea --config /etc/gitea/app.ini \
  admin user create \
  --username ledger-coder-a --user-type Bot \
  --email coder-a@bots.local --random-password \
  --access-token --access-token-name ledger \
  --access-token-scopes "write:issue,write:repository,read:user" \
  --must-change-password=false
```

Repeat per lane. Recommended set:

| account | lane | writes |
|---|---|---|
| `ledger-coder-a` … `ledger-coder-e` | coder lanes | comments, labels, issues |
| `ledger-validator` | validator | verified stamps, closes, pushes |
| `ledger-director` | director | mints, prompts, sweeps |
| `ledger-player` | scenario/player rows | scenario ledger writes |
| `ledger-auditor` | read-only auditor | optional ledger writes |

**Save the printed tokens immediately** — Gitea shows an access token only
once at creation. Store them in your password manager / secrets store, one
per lane; each lane host gets only its own token.

Notes:

- `--user-type Bot` marks the account as a bot (shows as `Bot` in the API).
- Scopes `write:issue,write:repository,read:user` are enough for all ledger
  writes; **git push uses a separate credential** (deploy token or the
  operator's git credential) — bot tokens are for the API, not necessarily
  for `git push`. If a lane must push `verify-*` refs as the bot, grant the
  repo scope and use the token over HTTPS.
- `--random-password` + `--must-change-password=false`: bots never log in
  interactively; the password is irrelevant but must exist.
- On older Gitea without `--user-type`, bots are just normal users — the
  workflow doesn't care about the `Bot` flag, only that writes are
  attributable.

## 2. Grant repo access

Bots need collaborator access on the ledger repo. As the repo owner (or an
admin) via API:

```bash
for bot in ledger-coder-a ledger-coder-b ledger-coder-c \
           ledger-validator ledger-director ledger-player ledger-auditor; do
  curl -X PUT -H "Authorization: token $ADMIN_TOKEN" \
    -H 'Content-Type: application/json' \
    -d '{"permission":"write"}' \
    "https://<forge>/api/v1/repos/<owner>/<repo>/collaborators/$bot"
done
```

(`tea api -X PUT /repos/<o>/<r>/collaborators/<bot> -d '{"permission":"write"}'`
works too.) Read back: `GET /repos/<o>/<r>/collaborators` should list them.

## 3. Register tea logins on each lane host

On **each machine that runs a lane** (not on the Gitea host):

```bash
tea login add --name ledger-coder-a \
  --url https://<forge> --token <that-lane's-token>
# NO --user flag — it triggers basic-auth and fails
tea logins   # verify it registered
```

## 4. Wire the lane env

Each lane exports its own login before ledger work — the tools pass it as
`tea api --login` per invocation:

```bash
export LEDGER_GITEA_LOGIN=ledger-coder-a   # coder A's session
export LEDGER_GITEA_LOGIN=ledger-validator # validator's session
```

`ledger_config.tea()` picks it up automatically; without it, writes record
as the default `tea` login (usually the shared operator account — avoid for
multi-lane work).

## 5. Verify attribution

Post a throwaway comment and check the author:

```bash
LEDGER_GITEA_LOGIN=ledger-coder-a python3 tools/comment.py <issue> \
  "Coder: A — attribution check"
tea api /repos/<o>/<r>/issues/<n>/comments | tail -20   # user.login == ledger-coder-a
```

Then delete the test comment if you like
(`DELETE /repos/{o}/{r}/issues/comments/<id>`).

## GitHub note

Bot accounts are a Gitea concept. On GitHub the equivalent is a **machine
user** (a separate GitHub account) or a GitHub App; `gh auth login` per lane
host with that account's token gives the same per-lane attribution. The
`LEDGER_GITEA_LOGIN` plumbing maps to whichever credential helper you use.
