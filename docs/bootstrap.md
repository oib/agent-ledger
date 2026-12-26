# Bootstrap checklist — for the agent setting up a friend's instance

You are bootstrapping the agent-ledger workflow for a new user. Work top to
bottom; every step has a verify. Stop and report rather than guessing when a
step fails twice.

Prereqs: a Linux host (or Incus host) you control, `tea` installed, and the
friend's forge reachable. All commands assume Debian 13; adjust otherwise.

## 1. Forge

- [ ] Gitea running and reachable — follow `docs/self-hosting-gitea.md`
      (Incus container + postgres + redis), or confirm an existing instance.
- [ ] Verify: `curl -s http://<host>:3000/api/v1/version` returns JSON.
- [ ] TLS/reverse proxy if the forge is not LAN-only (`ROOT_URL`,
      `REVERSE_PROXY_TRUSTED_PROXIES`).

## 2. Project workspace

- [ ] Create the project workspace folder per `docs/project-workspace.md` —
      a dedicated folder that is NOT a git checkout (`~/windsurf/<project>/`
      or `~/workspace/<project>/`), with at least the load-bearing five:
      `AGENTS.md`, `credentials/` (chmod 700), `scratch/`, `worktree/`,
      `tasks/`. Git clones live separately (convention `~/repos/<name>/`).
- [ ] Write the first `AGENTS.md` (project conventions, the workspace-vs-repo
      rule, live-ops rules) and `TOPOLOGY.md` if hosts exist.
- [ ] Verify: a file dropped in `scratch/` is definitionally sweepable —
      durable things have their homes from day one.

## 3. Lane host packages

- [ ] `docs/packages.md` §B on every machine that will run lanes:
      `git python3 python3-yaml openssh-client curl ca-certificates`.
- [ ] Verify: `python3 -c "import yaml"` and `git --version`.

## 4. Accounts and access

- [ ] `tea login add` for the operator account; verify `tea whoami` inside a
      git checkout.
- [ ] Bot accounts per `docs/bot-accounts.md` §1–2 (create Bot users, scoped
      tokens `write:issue,write:repository,read:user`, collaborator=write on
      the ledger repo). Save tokens to the secrets store — shown once.
- [ ] `tea login add` per lane host for each bot; verify `tea logins`.

## 5. The ledger repo

- [ ] Create the private ledger repo on the forge (or confirm it exists).
      The product repo's issues can be the ledger, or a dedicated repo.
- [ ] Clone `agent-ledger` next to the product checkout:
      `git clone https://<forge>/<owner>/agent-ledger.git`
- [ ] Set env on each lane host (`ledger.env.example`):
      `LEDGER_REPO`, `LEDGER_CHECKOUT`, `LEDGER_GITEA_LOGIN`, optional
      `LEDGER_HOLDS`, `LEDGER_OWNERS`.
- [ ] Verify config resolves:
      `cd <agent-ledger> && python3 tools/issue.py queue` (empty queues are fine).

## 6. Labels and templates

- [ ] Edit `tools/bootstrap_labels.py` `AREAS`/env list for the project, then
      `python3 tools/bootstrap_labels.py --dry-run` → real run.
- [ ] Verify: `tea api /repos/$LEDGER_REPO/labels` shows the taxonomy; spot
      check `state/needs-verify` exists (the validator queue marker).
- [ ] `.gitea/ISSUE_TEMPLATE/task.md` is picked up automatically on Gitea.

## 7. Smoke test (do this on the ledger repo itself)

- [ ] `python3 tools/issue.py open BOOTSTRAP-SMOKE-1 --title "bootstrap check" --next "close me"`
- [ ] `python3 tools/issue.py brief BOOTSTRAP-SMOKE-1`
- [ ] `python3 tools/comment.py BOOTSTRAP-SMOKE-1 "Coder: bootstrap — smoke test"`
- [ ] `python3 tools/issue.py close BOOTSTRAP-SMOKE-1 --result "bootstrap verified"`
- [ ] `python3 tools/close_guard.py --dry-run` runs clean.
- [ ] Close the smoke issue stays closed on the next `close_guard.py` run.

## 8. Guards and sweeps (cron)

- [ ] `close_guard.py` on a schedule — e.g. cron every 10 min:
      `*/10 * * * * cd /path/to/agent-ledger && /usr/bin/python3 tools/close_guard.py >> /var/log/close_guard.log 2>&1`
      (set `LEDGER_*` env in the crontab or a wrapper script — cron has a
      minimal environment).
- [ ] Optional: `state_label_sweep.py --dry-run` monthly.

## 9. Hand over

- [ ] Give the friend `README.md` + `docs/issue-ledger.md` +
      `docs/coder-lane.md` + `docs/prompts.md` (lane session openers).
- [ ] Copy `HOLDS.example.md` to `HOLDS.md` in the workspace, fill in their
      standing holds, point `LEDGER_HOLDS` at it.
- [ ] Mint the first real rows with `issue.py open`; dispatch with
      `prompt.py --post`.

## Known limits to tell the friend upfront

- `tea` is Gitea-only. On GitHub the workflow needs the `gh api` port noted
  in `docs/tea-cli.md` — the tools are written against `tea`.
- Label exclusivity (`state/*`, `owner/*`) is convention + tooling, not
  forge-enforced.
- `close_guard.py` keys on comment prefixes (`Validator: verified`, etc.) —
  lanes must stamp comments exactly.
- The validator/close-guard split assumes at least two trusted parties
  (coder lanes vs validator). A solo user can collapse the roles but should
  keep the stamp conventions so the guard stays meaningful.
