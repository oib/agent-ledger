# Session topologies — how roles map to agent sessions

The issue-ledger rules (`docs/issue-ledger.md`) define six roles: operator,
director, validator, coder, auditor, player. They are **roles, not sessions** —
how many agent sessions you run, and which roles share a session, is a
deployment decision. This file is the guide to that decision: the small shape
(3 sessions), the large shape (one session per role + N coder lanes), the
countings for each, the reasoning-tier leveling, and how the director assigns
work in each shape.

## The roles in one table

| role | writes product code? | mutates anything? | core duty |
|---|---|---|---|
| **operator** (human) | — | everything, by typed word | rulings, holds, fund/key/deploy gates |
| **director** | no | ledger only | mints rows, assigns lanes, writes `Prompt:` comments, relays rulings, sweeps |
| **validator** | no (except rebase carries) | pushes verified shas to main | independent verification, the push gate, closes rows |
| **coder** (lanes A/B/C/…) | yes | branches, ledger | works rows end to end, never closes |
| **auditor** | no | nothing — read-only everywhere | adversarial review: retests fixes, reads live state, files measured findings, corrects plans |
| **player** | no product code | sandboxes/replicas only | rehearses: smoke runs, scenario legs, wave rehearsals against pins |

The auditor and player roles are documented here because `issue-ledger.md`
predates their prominence. Both are **measurement roles**: neither authors
product code, so neither can ever conflict with the author–verifier separation
— which is exactly what makes them combinable (below).

## The one forbidden combination

**Author and verifier must never be the same session.** A coder lane never
validates its own work — this is the invariant the entire harness exists to
enforce, and every topology rule descends from it:

- The push gate (`Validator: verified <sha>` before main) is meaningless if
  the author's session can write the stamp.
- The failure mode is invisible in advance: the cases that matter are wrong
  in ways the author cannot see, by construction.

Everything else is negotiable; this is not. Even in the smallest shape, the
coder session and the validator session are different processes with different
contexts.

## What each combination costs and buys

### Director + validator — combinable, with eyes open

This is the most natural merge: neither role authors product code, so no
separation-of-duties violation exists. What you lose:

- **Throughput shape.** Validation is deep, long, sequential work (verify
  worktree, test suites, mutation matrices). Direction is interrupts —
  dispatching, correcting, answering. One session doing both serializes them:
  while a 4-minute consensus suite runs, dispatch questions wait. In practice
  this is acceptable up to ~2-3 active coder lanes.
- **A check on the director.** In the split shape, the validator can
  independently push back on a dispatch that produces unverifiable work.
  Combined, the same session grades its own dispatching. Compensation: the
  server-side verify-gate (pre-receive hook requiring the `Verified-By:`
  trailer) enforces the mechanics regardless of who holds the pen, and the
  auditor role independently reviews both.

What you keep: one less session to run, one less context to brief, and the
director's knowledge makes validation *faster* (the validator already knows
why the row exists). This combination is the recommended small-shape default
and survives even into large deployments — the reference deployment (below)
runs it.

### Auditor + player — combinable, naturally

Both are measurement roles; neither writes product code. The player's
mutations are confined to sandboxes and replicas; the auditor's discipline is
read-only everywhere including live. One session can hold both because the
disciplines don't conflict — but the session prompt must state both
explicitly, because the failure mode is asymmetric: a player action against a
live host is an incident, while an auditor action in a sandbox is nothing.

The combination is even synergistic: the auditor who just measured a defect
on the live fleet is the best possible designer of the player's rehearsal for
its fix — they know exactly which behavior the rehearsal must exercise, and
(as observed in practice) they catch coverage gaps a fresh context would
miss ("a plain rebuild runs the new code but not the live chain's rule
shape").

### Coder + anything — forbidden or foolish

- **Coder + validator: forbidden** (the one rule above).
- **Coder + director: foolish.** The director assigns work by reasoning tier
  and manages the board; a coder session with dispatch power routes around
  the queue discipline, and the self-pick mechanism (which exists precisely
  for unowned rows) becomes the normal path instead of the exception. Don't.

## The small shape — 3 sessions

Minimum viable harness that keeps every invariant:

| session | roles | model tier guidance |
|---|---|---|
| 1 | **director + validator** | highest tier available — validation is the deepest reasoning in the system |
| 2 | **coder** (single lane, conventionally still labeled `owner/A` or `owner/B`) | mid-to-high — see "leveling with one lane" below |
| 3 | **auditor + player** | high — audit quality is the early-warning system; cheap audits miss the expensive bugs |

Plus: the human operator, one bot account per lane identity (`ledger-coder-a`,
`ledger-validator`, `ledger-director` — the last two can share one bot if the
session is combined, though separate bots keep the ledger stamps
attributable), `ledger-player`/`ledger-auditor` similarly.

**Countings, small shape:**

| metric | value |
|---|---|
| agent sessions | 3 |
| bot accounts | 3–5 |
| rows in flight comfortably | 1–2 |
| validation throughput | ~1 row per deep-verify cycle, serialized with direction |
| coder parallelism | 1 (no parallelism — the queue is depth-1) |
| cost profile | fixed 3 sessions; no tier savings (one lane carries everything) |

**Leveling with one lane.** The A/B/C tier mapping (see below) collapses when
there is only one lane — every row lands on it regardless of effort. Two
consequences:

1. The single lane should run at **at least tier-B-equivalent** reasoning.
   Running a base-tier model as your only coder means consensus-adjacent rows
   either fail or — worse — produce plausible wrong work that costs validator
   time to bounce.
2. `flow/premium-model` becomes more important, not less: rows beyond the
   lane's tier must escalate (operator swaps the session's model for that
   stretch, or the director holds the row) rather than be attempted badly.

**When the small shape is enough:** a single active workstream, deploy waves
rare, no live-fleet audit surface, operator attention plentiful. It degrades
gracefully — the first pain you feel is validation serialization, then audit
absence.

## The large shape — one session per role, N coder lanes

The full lattice, as run in the reference deployment (a multi-island
blockchain fleet with continuous audit pressure):

| session | roles | count |
|---|---|---|
| director + validator | combined even here — the synergy holds at scale | 1 |
| coder lane A | base reasoning tier | 1 |
| coder lane B | mid tier | 1 |
| coder lane C | top tier | 1 |
| auditor + player | combined | 1 |

Total: **5 sessions** covering 6 roles. Fully split (every role its own
session) would be 7; in practice director+validator and auditor+player stay
combined because the synergies are real and the costs small. Split them when:
the validator queue is continuously deeper than one session can drain
(split director off), or the audit surface and the rehearsal calendar are
both heavy in the same windows (split auditor from player).

**Countings, large shape:**

| metric | value |
|---|---|
| agent sessions | 5 (4 fully-combined roles + 3 lanes), up to 7 split |
| bot accounts | 6–7 (one per lane + director + validator + player/auditor) |
| rows in flight comfortably | 6–10 (lanes parallel, validator serialized) |
| validation throughput | the bottleneck by design — deep verification is sequential |
| coder parallelism | 3 lanes, tier-routed |
| cost profile | tiered: expensive top-tier session only carries rows that need it |

## Reasoning tiers — the leveling system

Lanes are not interchangeable: they are **leveled by reasoning tier**, and the
tier is the assignment variable (operator rule, encoded in the minting rules):

| lane | tier | row types |
|---|---|---|
| **A** | base reasoning | routine fixes, mechanical work, docs, scripted ops, low-risk tooling |
| **B** | one above A | multi-component changes, moderate debugging, cross-repo work, deployment tooling with security constraints |
| **C** | one above B | consensus-adjacent, security-critical design, subtle distributed-systems reasoning, harness design for race/pin matrices |
| — | `flow/premium-model` label | beyond the top tier: the director routes to a stronger model or holds; a standard lane that picks one up must stop and escalate |

Why leveling pays:

1. **Cost follows difficulty.** Most rows in a healthy ledger are mechanical;
   running them all on a top-tier model wastes the budget that deep rows
   actually need.
2. **Quality follows fit.** The inverse failure is worse: a base-tier lane on
   a consensus row produces plausible-wrong work, and the validator pays the
   difference. The bounce cycle costs more than the tier upgrade would have.
3. **The tier mapping is honest about uncertainty.** The director assigns at
   mint by *expected* effort; a lane mid-row that discovers the row is deeper
   than its tier says so (a respin request is not a failure — attempting
   silently and failing is).

Model-choice note: tiers are about reasoning depth, not vendor. In practice
they map to model sizes within whatever family you run, and the operator
controls the mapping per lane session. Premium models often carry weekly
budgets — the tiering is what makes that arithmetic work.

## Director assignment mechanics

The director's assignment decisions, in both shapes:

1. **At mint**: every fresh row carries `owner/<lane>` chosen by effort tier
   (the mapping above). Owner-assigned mints are immediately visible to their
   lane — no cooling-off.
2. **Unowned rows wait for the director.** They are not pick-scan free game;
   the director assigns on the scan by the same tier mapping. (The
   cooling-off mechanics around self-pick are an operator-configured
   behavior — see the minting rules in `issue-ledger.md`.)
3. **Sequencing is part of assignment**: gates ("after the wave",
   "strictly after #X closes") belong in the dispatch comment, not just the
   lane's memory — lanes read the ledger, not chat. An instruction that
   exists only in session chat does not exist.
4. **Reassignment on evidence**: a respun row keeps its lane (the respin
   carries context), but repeated tier misjudgment is a director signal —
   re-tier the lane's future assignments, not just the row.
5. **Small-shape collapse**: with one lane, assignment is trivial (everything
   is lane A's) except the premium-model decision, which becomes the
   director's main routing judgment.

## Failure modes observed in practice (genericized)

Worth knowing before you pick a shape — all real, all from production use:

- **Lanes read the ledger, not chat.** A correction spoken in the director's
  session reply reaches only the operator. Every binding correction must land
  as a row comment. Three-cycle stalls ("waiting on the validator" when the
  ball was in the lane's court) trace to exactly this.
- **Label-write accidents are the most common ledger injury.** Per-label-id
  DELETEs and the bracket-array POST form exist because collection-endpoint
  DELETEs wipe label sets and wrong form shapes silently no-op. Every lane
  read-backs every write; the tools enforce what they can.
- **Combined sessions need explicit dual discipline.** The auditor+player
  session must hear "read-only on live, mutations only in sandboxes" as two
  separate sentences. The director+validator session must not let dispatch
  urgency truncate verification depth — the verify-gate mechanics help, but
  the depth judgment is the session's own.
- **Validation is the deliberate bottleneck in every shape.** Do not "fix"
  this by thinning verification; fix it by making evidence reproduction fast
  (byte-identical compositions, mutation matrices that discriminate,
  patch-id carries for mechanical rebases).
- **A stronger audit+player session pays for itself before waves.** The
  reference deployment's wave preflight absorbed seven tested corrections in
  one morning from the auditor — including two independently wave-failing
  defects. That session had read-only live access and a rehearsal sandbox,
  and nothing else.

## Choosing

Start small (3 sessions) when the ledger itself is young — the discipline
matters more than the parallelism, and a small shape with tight rules beats
a large shape with loose ones. Grow a lane when the queue stays deep for
days, not hours. Grow the audit+player session when you operate anything
live — the auditor is the only role whose entire job is finding what
everyone else missed, and the player is the only one who rehearses the
deploy before the deploy. Split combined sessions when the specific
serialization pain arrives, not before.
