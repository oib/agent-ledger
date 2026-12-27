# agent-ledger — agent guide

This repo is a **workflow harness**, not an application. It provides the tools
and rules for running a multi-lane agent team against a forge issue tracker.

## The one-paragraph model

Every unit of work is a **row** = one forge issue. The issue body carries a
YAML **row card** between `<!-- ledger-row:begin -->` / `<!-- ledger-row:end -->`
markers (text outside the markers is freeform, never rewritten). **Labels** carry
live state (`state/*`) and lane ownership (`owner/*`). The **comment thread is
the ledger**: every action is a signed comment (`Coder: X`, `Validator:`,
`Director:`). The latest `Prompt:` comment is the binding instruction for a row.

## Roles

- **Coder** (lanes A/B/C/…): works rows in `state/ready` assigned to their lane.
  Claims with `state/working`, commits with `Refs #n`, posts evidence, sets
  `state/needs-verify`. Never closes.
- **Validator**: independently verifies `state/needs-verify` rows, posts
  `Validator: verified <sha>`, pushes the stamped sha, closes after deploy
  evidence.
- **Director**: mints rows, dispatches prompts, relays operator rulings,
  runs sweeps. Does not self-verify.
- **Operator** (human): rulings, holds, fund/key/deploy gates.

## The project workspace

This harness assumes the project has a **workspace folder that is not a git
checkout** — one dedicated folder per project holding `AGENTS.md`/`AGENTS/`,
`TOPOLOGY.md`, `credentials/` (chmod 700, never in any repo), `tasks/`,
`plan/`, `scenarios/`, `worktree/` (lane worktrees — lanes never work in the
pristine clones), `scratch/` (sweepable), `archive/`, `backups/`, `bin/`,
`scripts/`, `tools/`, `tmp/`, `land/`, `docs/`. Git clones live separately
(`~/repos/<name>/`). See `docs/project-workspace.md` — set it up before the
first lane session.

## Rules that will bite you

- Read `docs/issue-ledger.md` and `docs/coder-lane.md` **before** acting — the
  label, ledger, and close rules are strict and enforced by `close_guard.py`.
  `docs/session-topology.md` explains how roles map to sessions (small and
  large shapes, reasoning tiers, director assignments).
- `comment.py` refuses secrets, idle comments, and un-chunked long comments.
- `tea`/`gh` writes are verified by read-back, always. Label writes use **ids**,
  never names. On Gitea POST `/labels` is additive and PUT replaces the whole
  set — prefer additive POST + per-label DELETE, avoid PUT (it silently drops
  forgotten labels), and read the issue back after every label write. The
  correct tea invocation for the additive POST is `-F 'labels=[<id>]'` —
  `-f` sends strings the API ignores silently, `-F labels=<id>` sends a bare
  number the Go endpoint rejects, and `-F labels[]=<id>` returns what looks
  like success but applies nothing. Only the bracket-array form applies;
  the read-back catches every wrong shape.
- No `state/*` label on scenario/player-reserved rows (`mark/scenario`).
- Never put key values, passwords, or credential URLs in comments or commits.

## Skills

`skills/` ships `SKILL.md` operational guides for the workflow itself —
`agent-ledger` (core), `ledger-coder`, `ledger-validator`, `ledger-director`,
`ledger-auditor-player`, `ledger-tools` — so lane sessions are self-briefing
instead of depending on prompt authors remembering the read-first list.
Bootstrap with `skills/install.sh` (symlinks into `~/.config/devin/skills`
by default; `--target`/`--copy`/`--force` options, existing skills are never
clobbered without `--force`).

## Tools

All tools live in `tools/` and are configured by `LEDGER_*` env vars — see
`ledger.env.example`. Quick map:

| tool | purpose |
|---|---|
| `issue.py open/brief/queue/close/rider/card` | row lifecycle on the forge |
| `comment.py` | guarded ledger comments + the one `Status:` comment |
| `prompt.py` | generate + post binding `Prompt:` comments |
| `verify.py` | post `Validator: verified <sha>` stamps |
| `close_guard.py` | cron guard against unvalidated closes |
| `state_label_sweep.py` | strip live `state/*` labels from closed issues |
| `bootstrap_labels.py` | one-time label taxonomy setup |
| `rowcard.py` | the card format (`--self-test` to check) |

Run tools as `python3 tools/<name>.py …` with `LEDGER_REPO`/`LEDGER_CHECKOUT`
set (see README quickstart).
