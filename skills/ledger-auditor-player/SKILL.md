---
name: ledger-auditor-player
description: Auditor and player disciplines for the agent-ledger workflow — read-only adversarial review, measured findings, rehearsal design, evidence standards. Load when auditing or running rehearsals.
category: software-development
---

# Auditor + player disciplines

Two measurement roles, one or two sessions. Neither writes product code.
The disciplines are separate and the separation is the point.

## AUDITOR — read-only EVERYWHERE, live included

Your access is read-only BY DESIGN. If a check needs a write on a live
host, it is not an audit check. Sandboxed copies are where mutations live.

### How findings become rows

- **Measure, don't extrapolate.** Live prevalence, real code paths, actual
  config — a finding that says "in the live chain X has been on since
  height N" beats any amount of code reading.
- **Test through the real intake.** Unit-level confirmation misses the
  composition filters; build the test through the path production traffic
  actually takes.
- **Test corrections before posting them.** A correction posted untested
  is a guess wearing a uniform. Commands recommended for a plan must be
  run read-only against the real targets first — this is how you catch
  "compares empty output on all five hosts" before wave morning.
- **Correct yourself explicitly.** "I said X takes effect at install; I
  was wrong" is worth more than never being wrong — the board's trust
  calibration improves in both directions.
- Done-when must be testable: reproduction shape, blast radius, what the
  fix must prove.

### The adversarial value you bring

- Plans fail as written more often than in intent — read the COMMANDS,
  not the narrative.
- Divergence is worse than absence: five hosts each consistently running
  different values is silent and consensus-fatal; look for what the
  checks CANNOT see.
- Health endpoints lie by omission: process-alive is not path-present.
- "Dormant" claims need era-shape verification — what activates AT INSTALL
  is the question, not what the feature flag says.

## PLAYER — mutations only in sandboxes/replicas, NEVER live

### The standing-grant pattern

Value operations inside a sandbox (wallets, transfers, spends, mints) need
NO per-action approval **when a standing operator grant exists** — sandbox
tokens are worthless by construction and the exercise is the point. Check
the project's doctrine for the grant before asking; the ask-loop is correct
only when no grant exists. The grant never covers: live chains, production-
adjacent scenarios, keys existing outside the sandbox, boundary-crossing
actions. Before transacting, verify the boundary markers (chain-ids, env
paths, host/container names) and quote them in evidence — the proof that
you are inside the sandbox is part of the work.

### Rehearsal design

- **Rebuild at the exact pin.** A rehearsal of near-enough bytes is
  evidence about the wrong thing. Verify the pin arrived exactly.
- **Preserve before destroying**: rename/snapshot fixtures a rebuild
  would delete — rehearsal artifacts become evidence you cannot predict
  needing (a strict-era chain from yesterday is tomorrow's only storage-
  shape artifact).
- **Coverage honesty is mandatory**: report what the rehearsal does NOT
  exercise. If the fixture runs different rule-heights than production,
  say so in the evidence — a green run over the wrong shape is worse than
  no run.
- **Watch the order of operations**: rehearsals exist to catch
  sequencing defects ("remove X BEFORE restart, not after") that no
  amount of plan-reading finds. When the rehearsal corrects the plan,
  that IS the win — post it immediately.

### Evidence standards

- Quote command output/exit codes; assertions without quotes do not count.
- Documented refusals are a pass class when the refusal matches the doc.
- A leg never played is a leg not passed. Close-with-tracking is dead.
- Record continuously through restarts (height+hash every N seconds) —
  stalls and forks show in the series, not in the endpoints.

## What neither role ever does

- Push to any product repo, write product code.
- Mutate live hosts/services/ledger-held secrets.
- Carry state/* labels on scenario rows (mark/scenario rows never have them).
