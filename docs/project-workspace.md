# The project workspace folder

The ledger tools are only half the setup. Every lane, validator, and the
operator also need a **project workspace** — a dedicated folder that is
*not a git checkout*, where the operational side of the project lives:
topology notes, credentials, scenario evidence, wave plans, scratch.
Cloning `agent-ledger` gives you the harness; this folder is where the
harness is *run from*.

## The one rule

**The workspace is not a repo, and repos are not the workspace.**

- Git clones live in a separate location (convention: `~/repos/<name>/`),
  pristine and disposable.
- The workspace holds everything that must survive a re-clone: evidence,
  keys, plans, runbooks, the agents' own operating guides.
- Nothing in the workspace is committed anywhere — it is operational
  state, not source. (Back it up by your own means if it matters.)
- The user's home directory is not a work area: the workspace folder is
  where loose files *go*, so nothing accumulates in `$HOME`.

Convention: `~/windsurf/<project>/` (or `~/workspace/<project>/` — pick
one and keep it). One workspace per project, never shared between projects.

## Standard layout

```
<project>/
  AGENTS.md          the workspace guide for agents — project conventions,
                     operator rulings, live-ops rules. Every lane reads this
                     first. Keep it current; it is the project's memory.
  AGENTS/            detail files too long for AGENTS.md (per-topic guides)
  TOPOLOGY.md        the live inventory: hosts, services, ports, ssh aliases,
                     which host runs what. The anti-confusion reference.
  credentials/       keys, tokens, wallet backups. chmod 700. NEVER inside
                     any git repo, never referenced by absolute path in
                     committed code.
  backups/           config/chain/database backups. chmod 700.
  scenarios/         test/scenario playbooks and their run evidence
  tasks/             wave checklists, exec sheets, preflight runbooks —
                     the operational choreography documents
  plan/              multi-row plans, megaplans, design explorations
  docs/              project-local docs, or symlinks into the real repo
                     for browsing without entering the checkout
  scripts/           operational scripts (fleet probes, health checks)
  bin/               small helper executables (commit wrappers, watchers)
  tools/             session tooling — inbox pollers, briefers, anything
                     an agent session runs directly
  worktree/          lane git worktrees. Lanes work HERE, not in the
                     pristine clones — one worktree per in-flight row keeps
                     parallel lanes from colliding on one checkout.
  land/              validator landing workspace (compose/merge/stamp)
  scratch/           the disposable working area. Everything in here may be
                     swept without asking. Because durable things have proper
                     homes above, a sweep is always safe — that is the point
                     of the layout.
  tmp/               short-lived scratchpad files (even more disposable)
  archive/           completed evidence bundles, tarballs of finished work —
                     kept, but out of the daily way
  webhook-inbox.jsonl  append-only spool of ledger events, if you run a
                     webhook watcher (lanes use it to notice row activity
                     without polling the forge)
```

Not every project needs every folder on day one — `AGENTS.md`,
`credentials/`, `scratch/`, `worktree/`, and `tasks/` are the load-bearing
five; the rest grow in as the project acquires the need.

## Why this layout pays for itself

- **Lanes parallelize safely**: `worktree/` gives each in-flight row its own
  checkout; the pristine clones stay clean for exactness verification.
- **Sweeps are safe**: scratch hygiene is only possible when durable things
  demonstrably live elsewhere — the layout is what makes "delete anything in
  scratch/" a non-event.
- **Secrets have exactly one home**: `credentials/` with strict permissions,
  outside every repo, means a secret found anywhere else is definitionally
  wrong.
- **Agents orient in seconds**: `AGENTS.md` + `TOPOLOGY.md` answer "what is
  this project, what hosts exist, what rules bite" before the first command.
- **Evidence is findable**: scenario/row evidence in `scenarios/` and
  `archive/` with date-prefixed names beats digging through scrollback.

## Wiring the harness to it

- `LEDGER_CHECKOUT` points at a git checkout (in `~/repos/`), not the
  workspace.
- `LEDGER_HOLDS` points at the workspace's `HOLDS.md`.
- Lane session openers (`docs/prompts.md`) should name the workspace path
  explicitly so every lane session starts oriented.
- Cron entries (close_guard etc.) run from the `agent-ledger` clone but may
  log into the workspace's `scratch/` or a log subfolder.
