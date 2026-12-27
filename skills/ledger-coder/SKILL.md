---
name: ledger-coder
description: Coder lane discipline for the agent-ledger workflow — claiming, worktrees, evidence standards, needs-verify handoff, respins, tier honesty. Load when working rows as a coder lane.
category: software-development
---

# Coder lane discipline

## The mechanical sequence

1. **Queue scan**: `python3 tools/issue.py queue` — rows in `state/ready`
   whose `owner/<lane>` names you. Unowned rows are NOT free game (they wait
   for director assignment; self-pick rules are operator-configured).
2. **Brief**: `python3 tools/issue.py brief <ROW>` — card, latest Prompt:,
   Status:, recent ledger entries. The latest Prompt: comment is binding.
3. **Claim BEFORE investigating** — `tools/issue.py claim` (guarded: reads
   labels first, conflict-errors on foreign-owned/working/post-claim rows).
   Hand-rolled label writes stomp parallel sessions.
4. **Work in a dedicated detached worktree** on origin/main — never in the
   pristine clone, never in a shared checkout (lanes share clones on the
   same host; branch switches under another session are a real failure mode).
5. **Commits**: `Refs #<row>` in the message; pre-commit hooks must pass.
   Use the project's commit wrapper if it has one (e.g. git-vcommit) —
   hooks run for minutes and a bare `git commit` can no-op silently.
6. **Verify your own work before handoff**: focused tests, mutation matrix
   where the row calls for it. Red-check: reverting the fix must kill the
   pins — otherwise the pins prove nothing.
7. **Push the sha to a scratch ref** if not on main:
   `git push origin <sha>:refs/heads/verify-<ROW>`. The sha MUST be
   fetchable before you flip needs-verify. Then READ BACK:
   `git ls-remote origin refs/heads/verify-<ROW>` — a push claim without
   refs-verified read-back is not evidence.
8. **Ledger evidence** — `comment.py` with real counts: what ran, where,
   what passed, honest gaps. Then `state/needs-verify` (remove
   `state/working`), update the one Status: comment. **Never close.**

## Evidence standards that survive validation

- **Byte-exact composition**: the validator reproduces your exact pushed
  bytes. "Works on my branch" without a pushed sha is nothing.
- **Mutation matrix**: pins red pre-fix for the right behavioral reason,
  green post-fix. A pin green both ways is a no-regression guard — say so
  honestly, don't sell it as a discriminator.
- **Negative controls**: what MUST NOT change, measured.
- **Honest disclosures**: process fumbles disclosed in the evidence build
  trust; discovered-by-validator fumbles destroy it.

## Respins

- A bounced row is yours — the respin carries your context.
- Rebase onto CURRENT main before re-delivery; check what landed since
  your base. A stale base can silently regress security fixes that landed
  meanwhile — diff-verify the machinery those fixes added.
- Fresh branch name if the old ref is tainted; honest refs this time.
- The mechanism the validator approved should survive byte-identical where
  possible — say so explicitly and prove it (diff the core files), it makes
  re-verification fast.

## Tier honesty

Your lane has a reasoning tier (A base / B mid / C top). If a row turns out
deeper than its tier mid-work: SAY SO — a respin request or escalation is
not a failure. Attempting silently and delivering plausible-wrong work
costs the validator more than the upgrade would have. Rows labeled
`flow/premium-model`: STOP and escalate, never attempt.

## What you never do

- Close an issue. Any issue. Ever.
- Push to main before `Validator: verified <sha>`.
- Force-push, amend, or rewrite a pushed commit.
- Put secrets in comments, commits, or env files in the repo.
- Work a gated row early because you are idle — gates are load-bearing
  ("post-wave", "after #X closes"). Idle is correct when the board is dry.
