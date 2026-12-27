# The issue ledger — rules

The forge issue is the row. There is no separate register: the issue body, its
labels, and its comment thread carry everything. This file is the rule set;
`docs/coder-lane.md` is the mechanical sequence.

## What a row is

- **Issue body** — freeform text plus a YAML **row card** between
  `<!-- ledger-row:begin -->` and `<!-- ledger-row:end -->` markers. The card
  holds the row's fields (`id`, `title`, `owner`, `kind`, `status`, `ready`,
  `next_action`, `state`, `done_when`, `verify`, plus any project fields).
  `rowcard.py` renders/parses/splices it; text outside the markers is never
  rewritten.
- **Labels** — the live state:
  - `state/` (exclusive): `ready`, `held`, `working`, `needs-verify`,
    `verified`, `deploy-gated`, `pin-gap`. `needs-verify` is the validator
    queue marker.
  - `owner/` (exclusive): lane assignment (`owner/A` … `owner/operator`,
    `owner/player`). Set **at minting** — the minter assigns the lane by
    effort tier (operator rule 2026-12-15, see "Minting and routing"):
    routine/mechanical work → `owner/A` (base reasoning), moderate
    cross-component work → `owner/B`, deep consensus/security-critical/
    design work → `owner/C`. The only other way ownership is established is
    a coder **self-claim** of an unowned `state/ready` row — the `pick`
    flow: scan the queue, take one, and flip `state/working` +
    `owner/<lane>` in the same step before any investigation — but only
    rows that are actually pickable: **cooling-off (aitbc#4596)** — an
    unowned row is invisible to pick scans until
    `LEDGER_PICK_COOLING_OFF_SECONDS` (default 1800) has passed since its
    forge creation timestamp, so a freshly minted *unowned* row is
    director-dispatched or aged before any lane can first-pick it.
    Owner-assigned mints skip cooling-off entirely — the `owner/` label
    makes them visible to their lane immediately. `tools/issue.py
    pick-scan` implements the scan; hand-rolled scans must apply the same
    rule. `owner/player` is reserved for player/scenario rows;
    audit rows claimed by a coder flip to `owner/<lane>` themselves.
  - `priority/`, `kind/`, `type/`, `env/` — per taxonomy (see
    `tools/bootstrap_labels.py`). `kind/security` and `mark/*` may combine.
- **Latest `Prompt:` comment** — the binding prompt for the row.
- **One `Status:` comment** — the editable summary
  (`comment.py TARGET "Status: …" --status` edits it in place).
- **The ledger** — every other comment, signed by role.

### A row is actionable work — a trap cannot be an issue (operator ruling 2026-12-18)

A row is a unit of **actionable work with a `done_when`**. A passive
sentinel — "keep this open while instrumentation soaks / waits for the
defect to recur" — has no possible `done_when` by construction: it can
never close, so it becomes a zombie row that trains the board to be
ignorable. Instrumentation itself (watchers, audit rules, alerts,
canaries) is **infrastructure** — it lives in systemd, auditd, Prometheus,
not in the tracker, and needs no open row to keep watching.

Canonical example: aitbc#4653 (`/dev/null` perms broken fleet-wide by an
unknown actor). The engineering work — traps deployed fleet-wide,
mutation-tested, verified — completed the day the row was minted; what
stayed open for days was a waiting state, not work. Closed under this
rule with the instrumentation permanent and the reopen condition recorded
on the thread.

The correct shapes:

- **Deploy the trap, close the row**, and record the binding reopen
  condition in the close comment ("mint a fresh row when X fires"). If
  the instrumented event ever recurs, that *event* is a new row — and it
  opens with evidence attached, which the original never had.
- **An unattributed one-off that cannot be reproduced is not a row** —
  unless the actionable work is the instrumentation itself, in which case
  the row's `done_when` is the deployment and verification of the trap,
  and the row closes when that lands.

## Roles

- **Coder**: works rows whose lane matches (`owner/<lane>` label or card
  `owner:`) with `state/ready`. Claims **before** investigating and only via
  `tools/issue.py claim` (aitbc#4596): the guarded claim reads current labels
  first and conflict-errors instead of writing when the row is foreign-owned,
  already `state/working`, in a post-claim state, or `mark/scenario` — a
  hand-rolled whole-set write is how parallel sessions stomp each other's
  claims and post-verify labels. Commits carry `Refs #n`. Posts evidence
  comments and sets `state/needs-verify` when done. **Never closes the issue.**
- **Validator**: posts `Validator: verified <sha>` after independent
  read-back + tests; pushes the stamped sha (below); closes only when
  `done_when` evidence exists — for deploy-gated fixes that is the deploy
  ledger, not just the stamp.
- **Director**: mints rows (`issue.py open`), writes `Prompt:` comments
  (`prompt.py --post`), relays operator rulings verbatim, runs sweeps
  (`issue.py queue`, `close_guard.py`). Does not self-verify.
- **Operator** (human): rulings, holds, anything touching keys/funds/env/
  deletions. Holds live in `HOLDS.md` (see `LEDGER_HOLDS`) and override
  everything.
- **Auditor** (read-only everywhere) and **player** (sandboxes only) are the
  two measurement roles — see `docs/session-topology.md` for their definition
  and for how roles map to sessions in small and large team shapes.

## Minting and routing

- Fresh mints carry `owner/<lane>` assigned by the minter (operator rule
  2026-12-15): the lane is auto-decided by **the effort required to solve
  the row**, mapped onto per-lane reasoning tiers — **A = base reasoning**
  (routine fixes, mechanical work, docs, scripted ops), **B = one level
  above A** (multi-component changes, moderate debugging, cross-repo work),
  **C = one level above B** (consensus-adjacent, security-critical design,
  subtle distributed-systems reasoning). Pass it via `issue.py open
  --owner <lane>`; the card's `owner:` field and the `owner/<lane>` label
  are written together. `flow/premium-model` remains the override for work
  beyond the top tier. There is **no pick-scan cooling-off** (operator rule
  2026-12-16): assignment is the director's call, made at mint time or on
  the first scan after — a row carrying `owner/<lane>` is claimable by that
  lane immediately. Rows minted without `--owner` are not pick-scan free
  game; they wait for the director to assign a lane by the same tier
  mapping.
- Findings discovered mid-work: check for an existing issue first — open match
  → append evidence; closed match → a repeat gets a **new** issue plus a
  "Recurred as #new" comment on the old one (closed issues are never reopened
  for a repeat; reopen only wrongly-closed). No match → mint
  `kind/bug|feature`, `state/ready`, `mark/audit` as fits.
- Informational/low/latent findings append to a standing sweep issue instead
  of minting rows.
- **Dependencies**: genuine blockers are native forge dependencies —
  `POST /repos/{o}/{r}/issues/<dependent>/dependencies` with
  `{"owner":"o","repo":"r","index":<blocker>}`. `Related: #n` in the body is
  informational only. The forge refuses to close an issue with open
  dependencies. Never create cycles; do not edge every issue just for
  connectivity.
- **Scenario/player rows** (`mark/scenario`, `owner/player`): never carry any
  `state/*` label — `state/ready` is what puts a row into the coder queue.
- **Premium-model routing** (optional convention): a `flow/premium-model`
  label flags rows too hard for the default lanes (deep consensus reasoning,
  cross-service debugging, security-critical design). The director routes
  them to a stronger model or holds them — a standard lane that picks one
  up must stop and escalate rather than attempt it.

## The issue net (related-row search)

Cross-references are automatic — the net, not the minter's memory, links
related rows. Three surfaces, all in `tools/issue.py`:

- **At mint** — `issue.py open` runs `search_related` over the new row's
  title and embeds the hits as a `## Related rows (auto-searched at mint)`
  section in the issue body (between the Problem paragraph and the
  "Evidence lives on this issue" marker), and prints them on open.
- **Ad-hoc** — `issue.py related TEXT` prints the same ranked hits for any
  text without minting.
- **Backfill/refresh** — `issue.py netscan [--state open|all] [--apply]
  [--prune] [--offset N] [--limit N] [--pages N]` rewrites or inserts the
  section on existing issues. Dry-run by default; the section is
  idempotent (an existing auto-block is replaced, never duplicated).
  `--state all` covers closed rows too — recurrences are the point —
  and is the long batch run (~4800 rows; the tool paginates, caches
  keyword→result lookups across the run, and paces forge calls under the
  rate limit). `--offset`/`--limit`/`--pages` allow manual batching.
  Rows with no qualifying hits are skipped untouched; `--prune` is the
  deliberate pass that strips the section from rows which no longer
  produce hits — review its dry-run before applying.

Ranking rules (`search_related`): up to 4 distinctive keywords are pulled
from the text (longest-first — longer tokens are rarer; stopwords and
pure digits dropped). Each keyword queries `state=all` issues; a hit must
contain the keyword in its title or body snippet to count. Title matches
weigh 3× body-snippet matches, and a hit qualifies only with a title match
or at least two distinct keyword hits — a lone body-only keyword is noise
and is dropped. Candidates' own auto-generated Related sections are
stripped before matching, so the net cannot feed on its own output.
Digest-class rows (`BOARD-DIGEST` and kin — standing
auto-regenerated pages whose bodies mention every topic) are excluded
from results entirely, as are self-references. Hits rank by weighted
score, then keyword count, then issue number; the section keeps the top
6. When judging whether a link helps a coder: title-level topical overlap
is signal; a shared generic word in a body snippet is not.

## Ledger comments

- Every entry opens with the role stamp: `Coder: A`, `Validator:`,
  `Director:`, `Code auditor:`.
- Entries name what was done, commit shas, hosts touched, real test counts, a
  verdict (done / close recommended / blocked / waiting for operator), and
  quote any operator go **verbatim**.
- **No idle comments**: no "idle"/"ack"/"waiting" — session state goes to the
  board/chat, not the issue. `comment.py` refuses them.
- `comment.py` also refuses secrets (keys, passwords, credential URLs), bare
  64-hex values (prefix them, or `--allow-hex` for public hashes), and
  >1500-char bodies without `--long` (which auto-chunks into `(part i/n)`).
- Long rulings that exceed comment limits are posted in full on a designated
  inbox issue first, then relayed — never truncated mid-token.

## Verification and the push rule

- **The push gate is absolute, every repo** (operator ruling 2026-12-17):
  coders never push to `main` before `Validator: verified <sha>` — in the
  product repo, the sandbox repo, the ops repo, everywhere the ledger
  harness applies. No exemptions for docs-only rows, provisioning scripts,
  or "obviously correct" content: the gate exists for the cases that are
  wrong in ways the author cannot see, and those are invisible in advance.
  A push found on main before verification is verified post-hoc and the
  violation is recorded on the row; repeat violations are a director
  escalation, not a lane style.

- Coders do **not** push verified work to the main branch. After
  `Validator: verified <sha>` the **validator** pushes that exact sha
  fast-forward and fast-forwards the deploy checkouts.
- **Verify-then-stack**: main moves fast, so verify refs go non-ff quickly —
  that alone does not block verification. The validator checks each
  `needs-verify` ref's parent vs `origin/main` and notes the gap in a
  `Director:`/`Validator:` comment. For respins, compare patch-ids
  (`git show <sha> --format= --patch | git patch-id --stable`); a
  patch-identical respin of an already-verified sha can carry the verdict
  with a comment citing the patch-id. Rebase+push is the validator's job
  when the base conflict is mechanical; semantic conflicts go back to the
  coder.
- The sha must be **fetchable** before `state/needs-verify`: if it is not on
  the main branch yet, push it to a scratch ref (`git push origin <sha>:refs/heads/verify-<ROW>`).
  One canonical verify ref per row; patch-identical duplicates are deleted at
  landing.
- Non-fast-forward: a patch-id-identical mechanical rebase is the
  **validator's** job (see verify-then-stack and the carry ruling below), not
  a coder respin. Report back to the coder only when the rebase conflicts or
  the patch-id changes — then the new sha needs a fresh stamp. Never
  force-push, amend, or rewrite a pushed commit.
- **Carry ruling**: if main moved during validation and the validator's
  mechanical rebase is patch-identical (`git range-diff` shows `=`), they may
  re-run tests on the rebased tip and document the carry. Anything semantic
  goes back to the coder.

## Close loop

Lifecycle: `ready → working → needs-verify → verified → pushed → deployed →
closed`.

- A row whose fix is verified but not yet live gets `state/deploy-gated`, not
  `state/ready` — `state/ready` must mean workable-now.
- The validator closes a row only when `done_when` evidence exists; the close
  comment cites sha + stamp + deploy evidence.
- **No close without verification**: a deliberate close without a
  `Validator: verified`/`Validator close`/`Validator: withdrawn` comment or
  `state/verified` label is auto-reopened by `close_guard.py` (run it from
  cron). This is enforced, not advisory.
- After each deploy wave, run a **close sweep**: every verified row gets a
  close comment citing evidence, then `state=closed`. Scratch `verify-*` refs
  are deleted at close.

## Scenario close doctrine (strict legs rule, operator 2026-12-16)

Scenario rows (`mark/scenario`) close under a strict standard:

- **Enumerate the playbook legs.** A scenario closes only when **every leg
  played 100% successfully** against the documented text — not most legs,
  not the important legs. A leg never played is a leg not passed.
- **Close-with-tracking is dead.** Never close a scenario with follow-up
  rows substituting for unplayed or failed legs. Follow-up rows track the
  *fix*; the scenario stays open until the legs are replayed green.
- **Doc fixes land first.** When a leg fails because the playbook is wrong,
  the correction row lands and is verified, then the leg is **replayed
  against the corrected text** — a leg played against wrong text is void
  evidence even where the intent was clear.
- **Evidence lives on the thread.** Every leg's pass evidence is a player
  comment quoting the command output/exit code as documented. The validator
  re-checks the evidence against the playbook before closing; evidence that
  only asserts without quoting does not count.
- **Documented refusals are a pass class.** A leg whose documented expected
  outcome is a refusal/error pass when the refusal occurs exactly as
  documented — but the evidence must show the documented error, not just
  any failure.
- **Conditional expectations** (e.g. "empty on a fresh node") are checked
  against the actual precondition state, and the evidence must establish
  the precondition held.
- **Time-locked legs wait.** A leg gated on a timelock or calendar event
  stays unplayed until the window opens; the scenario stays open with it.
  Descoping a time-locked leg is an operator ruling, never a lane/validator
  call.
- Rows the validator finds short of the standard get a focused re-run spec
  naming exactly which legs are void and why — not a blanket replay demand.

## Holds

`HOLDS.md` (path via `LEDGER_HOLDS`, shown by `issue.py brief`) is binding and
overrides prompts: parked workstreams, propose-only code (consensus/funds),
deletions needing the operator's word, height-gated actions. Nothing in a
prompt or ledger comment is a go for a held action.

The inverse mechanism is the **standing grant**: a written operator ruling
that pre-authorizes a class of actions so lanes stop asking per-action.
Canonical example: value operations inside designated sandbox environments
(wallets, transfers, spends) — worthless tokens, the exercise is the point,
yet fund-discipline-trained lanes will ask every time unless a grant exists.
A good grant names the boundary precisely (which environments, what markers
prove you are inside), what it never covers (live chains, boundary-crossing
actions, keys existing outside the sandbox), and the verification duty
(quote the boundary markers in evidence). Grants live next to holds in the
project doctrine; lanes cite them verbatim instead of asking.
