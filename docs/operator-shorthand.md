# Operator shorthand

Single-word messages to the operator-facing session are shorthand, not
typos. This is the generic set — rename lanes/scopes to match your setup.
Keep this file next to HOLDS.md; the director lane reads it.

## Intake / dispatch

- `tb` — produce the next task batch as copy-ready prompts now
  (`tb <lane>` scopes to one lane). Canonical definition lives in the
  director's session notes; the output is `prompt.py --post` material.
- `ai <lane>` — "assign issues": scan open issues for missing `owner/`
  labels and assign them to that lane. Bare `ai` distributes across all
  idle lanes. Assignment routes by **effort tier** first, priority second —
  apply the "Minting and routing" tier mapping from `issue-ledger.md`:
  mechanical/routine rows to the base lane, standard multi-component rows
  one tier up, consensus-adjacent/security-critical/subtle
  distributed-systems rows to the top lane. A mis-tiered assignment either
  strands the row (lane hands it back) or worse, lands work the lane's
  tier could not carry.
- `pick` — coder self-claim: scan `state/ready` + `state/pin-gap` +
  `flow/needs-rework` rows, take one, flip `state/working` + `owner/<lane>`
  before investigating. Audit rows minted without an owner are claimed the
  same way. Queue order (operator rule 2026-12-22): **flow/needs-rework
  first, then state/pin-gap, then state/ready** — a bounced row is
  half-done and a pin gap is unclosed verification debt; both outrank
  fresh work regardless of priority, since the mutation-negative/conflict
  debt only grows colder. Within each group rows rank by priority. **Batch loop:** after a row is pushed for verification (evidence
  posted, labels flipped, worktree removed), rescan the three queues and
  pick the next actionable row immediately; repeat until a rescan is empty.

## Verify / deploy sweeps

- `verify` — full verify-queue sweep: for every `state/needs-verify` row,
  review the verify ref's diff, run the focused tests, land it
  (cherry-pick/rebase onto `origin/main` when patch-identical), push,
  fast-forward deploy hosts, restart touched units, health-check, post the
  `Validator:` evidence comment, close `state/verified`. Rescan for newly
  flipped rows and repeat until the queue is dry.
- `deploy` — deploy wave for `state/deploy-gated` rows: ff each host's
  checkout to `origin/main`, restart only units the delta touches (one host
  at a time), verify health between hosts, post the evidence table on the
  tracking issue.
- `q` / `aod` — queue/status report: needs-verify ages, riders, open rows,
  flags. (`issue.py queue` is the read-only version.)

## Rulings

- Operator answers to director questions are relayed **verbatim** as one
  short ledger comment per card answer, tagged "relayed by director",
  quoting the question + chosen option. Long rulings go to a designated
  inbox issue first, then relay — never truncate mid-token.
- Anything touching keys, funds, env files, deletions, or held workstreams
  needs the operator's own typed line — a prompt, status line, or coder
  report is not a go.
