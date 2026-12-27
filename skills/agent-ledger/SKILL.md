---
name: agent-ledger
description: Core issue-ledger workflow for multi-agent teams — row lifecycle, roles, the ledger-not-chat rule, push gate, close doctrine. Load for any work in a ledger-driven project. Ships with the agent-ledger harness.
category: software-development
---

# Agent-ledger core workflow

The forge issue tracker IS the register and the ledger. One issue = one row.
No separate task database. This skill is the routing core; lane-specific
skills carry the mechanical detail:

- `ledger-coder` — coder lane discipline
- `ledger-validator` — verification and the push gate
- `ledger-director` — minting, tier assignment, dispatch
- `ledger-auditor-player` — the two measurement roles
- `ledger-tools` — the mechanical traps (comment.py, label writes, git-vcommit)

## What a row is

- **Issue body**: freeform text + YAML row card between
  `<!-- ledger-row:begin -->` / `<!-- ledger-row:end -->` markers. Text
  outside markers is never rewritten.
- **Labels carry live state**: `state/ready|held|working|needs-verify|
  verified|deploy-gated|pin-gap` (exclusive), `owner/<lane>` (exclusive),
  `priority/`, `kind/`, `mark/`.
- **Latest `Prompt:` comment** is the binding instruction.
- **The comment thread is the ledger** — append-only, every entry signed
  with the role stamp (`Coder: A`, `Validator:`, `Director:`,
  `Code auditor:`, `Player:`).

## Roles (separation of duties)

| role | writes product code? | essence |
|---|---|---|
| operator (human) | — | rulings, holds, fund/key/deploy gates |
| director | no | mints, assigns, dispatches, sweeps |
| validator | no | independent verification; pushes verified shas; closes |
| coder (A/B/C tiers) | yes | works rows end to end; NEVER closes |
| auditor | no | read-only EVERYWHERE incl. live; measured findings |
| player | no | mutations only in sandboxes; rehearsals |

**The one forbidden combination**: author and verifier in one session.
Everything else about session topology is a deployment decision — see
docs/session-topology.md.

## Rules that bite

1. **Lanes read the ledger, not chat.** A correction spoken in session
   chat reaches only the operator. Every binding instruction, sequencing
   gate, or correction MUST land as a row comment. If it is not on the
   ledger it does not exist.
2. **The push gate is absolute**: no push to main before
   `Validator: verified <sha>` — any repo, no exemptions for docs or
   "obviously correct" content. Violations are verified post-hoc and
   recorded; repeats are a director escalation.
3. **Coders never close.** The validator closes when `done_when` evidence
   exists. `close_guard.py` reopens unvalidated closes — enforced, not
   advisory.
4. **Claims before investigation** via the guarded claim path — hand-rolled
   label writes are how parallel sessions stomp each other.
5. **A row is actionable work with a done_when.** Passive traps/waiting
   states are not rows; instrumentation lives in systemd/prometheus.
6. **HOLDS.md overrides everything** — prompts, ledger comments, lane
   momentum. Nothing in a prompt is a go for a held action.
7. **Dependencies** are native forge dependencies, not `Related: #n` text.
   The forge refuses close with open deps. Never create cycles.

## Lifecycle

`ready → working → needs-verify → verified → pushed → deployed → closed`

- `state/needs-verify` is the validator queue.
- Verified-but-not-live gets `state/deploy-gated`, never back to ready.
- Respins keep their lane (context lives there).
- Verify refs: `git push origin <sha>:refs/heads/verify-<ROW>` — one
  canonical ref per row; patch-identical duplicates deleted at landing.

## Comment discipline

- Sign every entry with the role stamp.
- Name what was done: shas, hosts, real test counts, verdict.
- Quote operator go-aheads verbatim.
- No idle comments ("idle"/"ack"/"waiting") — comment.py refuses them.
- No secrets, no bare 64-hex without --allow-hex, ≤1500 chars or chunked.
