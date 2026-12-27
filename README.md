# agent-ledger

A workflow harness that turns a forge's **issue tracker into the register and the
ledger** for multi-agent software work. One issue = one row: the issue body
carries a YAML row card, labels carry lifecycle state, and the comment thread is
the append-only ledger every agent reads before acting.

It exists so several AI coding lanes (coders, a validator, a director, an
operator) can share one queue without a separate task database: pick up a row,
claim it, commit with `Refs #n`, post evidence, set `state/needs-verify`, and a
validator stamps `Validator: verified <sha>` before anything lands.

Born from the AITBC project's issue-ledger workflow; this repo is the
genericized, forge-agnostic core.

## Layout

```
tools/
  ledger_config.py    shared config (LEDGER_* env) + tea API client with retries
  rowcard.py          render/parse/splice the YAML row card in an issue body
  issue.py            open / close / queue / brief / rider / card
  comment.py          guarded ledger comments (secret/idle/length checks, chunking)
  prompt.py           generate + post "Prompt:" comments for a row
  verify.py           post "Validator: verified <sha>" stamps
  webhook_inbox.py    forge webhook -> spool listener (see docs/webhook-inbox.md)
  close_guard.py      cron guard: auto-reopen issues closed without validation
  state_label_sweep.py strip live state/* labels from closed issues
  bootstrap_labels.py create the label taxonomy on a fresh repo
docs/
  bootstrap.md          step-by-step checklist for bootstrapping a new instance
  issue-ledger.md     the rules (roles, labels, ledger, close loop)
  coder-lane.md       the mechanical coder sequence, end to end
  tea-cli.md          tea/Gitea API quirks + GitHub notes
  prompts.md          copy-ready session prompts per lane
  self-hosting-gitea.md  Incus container + Gitea/Postgres/Redis install guide
skills/              agent skills for the workflow itself (core, per-role lanes,
                     tooling traps) — `skills/install.sh` bootstraps them into
                     the agent's skills directory so every lane session is
                     self-briefing
  packages.md            Debian packages for the forge container and lane hosts
  bot-accounts.md        lane bot users, scoped tokens, tea logins
  operator-shorthand.md  single-word operator commands (tb, ai, pick, verify, deploy, q)
  session-topology.md    small vs large team shapes: which roles share a session,
                         countings, reasoning tiers (A/B/C), director assignments
  webhook-inbox.md       install/use of the webhook spooler — push-style notice
                         of ledger activity for the director session
  project-workspace.md   the project workspace folder — where ops state lives
                         (NOT a git checkout): credentials, tasks, worktrees
ledger.env.example
HOLDS.example.md         template for the binding operator-holds file
.gitea/ISSUE_TEMPLATE/task.md
```

## Quickstart

**No Gitea yet?** `docs/self-hosting-gitea.md` walks through an Incus
container with Gitea + PostgreSQL + Redis from scratch (~30–45 min).

1. **Clone** this repo next to your project checkout (or inside it — the tools
   only need a git context for `tea`). Also set up the **project workspace**
   folder per `docs/project-workspace.md` — a dedicated, non-git folder where
   credentials, wave plans, lane worktrees, and scratch live. The harness
   runs from there; the clones stay pristine.

2. **Configure** — copy `ledger.env.example` values into your env:

   ```bash
   export LEDGER_REPO=you/your-project     # the repo whose issues are the ledger
   export LEDGER_CHECKOUT=/path/to/your-project   # any git checkout; tea runs here
   export LEDGER_GITEA_LOGIN=your-bot      # optional lane login
   ```

   If `LEDGER_CHECKOUT`'s `origin` already points at the ledger repo,
   `LEDGER_REPO` can be omitted.

3. **tea login** — `tea` needs a login for your forge:

   ```bash
   tea login add --name gitea --url https://your-gitea --token <token>
   tea logins   # verify
   ```

4. **Labels** — create the taxonomy once:

   ```bash
   python3 tools/bootstrap_labels.py --dry-run
   python3 tools/bootstrap_labels.py
   ```

   Edit `AREAS`/`env/` in `bootstrap_labels.py` for your project first.

5. **Mint a row**:

   ```bash
   python3 tools/issue.py open MY-ROW-1 --title "fix the flake" --next "pin the test"
   python3 tools/issue.py brief MY-ROW-1
   ```

6. Read `docs/issue-ledger.md` for the rules and `docs/coder-lane.md` for the
   end-to-end sequence before running lanes.

## Forge support

Primary target is **Gitea + `tea`** (self-hosted or gitea.com). The REST calls
are plain forge API; `docs/tea-cli.md` lists the Gitea-specific quirks and what
changes on GitHub (`gh api` equivalents).

## License / privacy

Private workflow tooling. Do not publish fleet topology, hostnames, keys, or
operator identities derived from the original deployment.
