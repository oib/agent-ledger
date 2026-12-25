# Coder lane workflow — mechanics

How a coder row actually runs end to end. The rules live in
`docs/issue-ledger.md`; this file is the sequence. Commands assume
`LEDGER_REPO`/`LEDGER_CHECKOUT` are set and you run from the `tools/` dir's
parent (or use full paths).

**Lane reasoning tiers** (operator rule 2026-12-15): rows are minted with
`owner/<lane>` chosen by the effort to solve them — **A = base reasoning**,
**B = one level above A**, **C = one level above B**. A lane works the rows
routed to it; self-claim (`pick`) is only for rows minted without an owner.

## 1. Pick up the row

```bash
python3 tools/issue.py brief ROW-ID        # or #issue-number
```

Read HOLDS first (it overrides everything), then the row card, `next_action`,
`done_when`, `verify`, and the last ledger entries. Check for an existing
claim/`Prompt:` comment and prior commits (`git log --grep "Refs #<issue>"`)
before writing anything.

**Claim before investigating** — and ONLY through the guarded claim path
(aitbc#4596):

```bash
python3 tools/issue.py claim ROW-ID --lane X     # or #issue-number
```

`claim` reads the issue's current labels first and **conflict-errors
instead of writing** when the row is owned by another lane, already in
`state/working`, in a post-claim state (`state/needs-verify`/`verified`/
`deploy-gated` — a claim there would group-evict the verify state, the
aitbc#4594 stomp), or `mark/scenario`. It writes additive POST +
per-label DELETE only (never whole-set PUT) and verifies by read-back.
Hand-rolled curl/tea label writes for claiming are forbidden — they are
exactly how parallel sessions stomp each other. For genuinely unusual
transitions the tool doesn't cover, additive POST + per-label DELETE by
hand is the fallback: on Gitea POST `/labels` is additive and PUT
replaces the whole set, so never PUT, and always read back.

## 1b. The pick scan

Scan with `python3 tools/issue.py pick-scan` (or apply the same ordering
in a hand-rolled scan): **flow/needs-rework first, then state/pin-gap,
then state/ready** (operator rule 2026-12-22) — a bounced fix is half-done
and a pin gap is unclosed verification debt; both outrank fresh work
regardless of priority. Within each group: priority hotfix/high/normal/low. **Assignment is the director's call (operator rule
2026-12-16, superseding the aitbc#4596 cooling-off):** every minted row
carries `owner/<lane>` assigned by the needed reasoning tier — **A = base**
(routine fixes, mechanical work, docs, scripted ops), **B = one up**
(multi-component changes, moderate debugging, cross-repo work), **C = top**
(consensus-adjacent, security-critical design, subtle distributed-systems
reasoning). An owned row is visible to its lane immediately — there is no
cooling-off. A row with no `owner/` label is **not** pick-scan free game:
it waits for the director to assign a lane by the same tier mapping; lanes
that spot an unowned row flag it for dispatch rather than claiming it.

**Cross-lane picking with a claim-lock** (operator ruling 2026-12-25,
the aitbc#5269 collision lesson — two lanes independently implemented the
same row when one cross-picked it while its owner was silently row-active):
a lane may pick a row owned by another lane **only after locking the claim
visibly before any work starts** — (1) comment on the row stating the
cross-lane intent, and (2) flip the `owner/` label to the picking lane via
the guarded claim path, both *before* investigation or implementation
begins. The lock is what makes duplication visible within one scan; the
collision it prevents is not the picking itself but the invisibility of a
lane already being row-active. Without the lock, cross-lane picking is not
legal; a validator ruling or lane-local decision cannot substitute for it.
An idle lane with no legal pick stands by — idle is acceptable.

## 2. Work in a dedicated worktree

```bash
cd /path/to/product-repo && git fetch origin
git worktree add --detach /path/to/worktrees/<lane>-<session>-<task-name> origin/main
cd /path/to/worktrees/<lane>-<session>-<task-name>
```

- **Namespace the worktree with a per-session disambiguator** (lane +
  session id/starting word) when parallel same-letter sessions can run
  (aitbc#4596): one C session's cleanup removed the other C session's
  dirty worktree mid-respin. Corollary: **never remove a worktree you did
  not create in this session** — a dirty foreign worktree is a live
  sibling, not garbage. Cleanup automation must match on the session's
  own namespace prefix, never on the shared parent dir.
- Detached HEAD on current `origin/main`; never commit in the reference clone
  or another lane's worktree.
- **Checkout roles are fixed; crossing them is the violation, in both
  directions** (operator ruling 2026-12-25, after both directions fired the
  same day). A production/reference checkout (`/opt/aitbc` on a fleet host,
  any checkout services run from) is never a workspace: no commits, no
  train-building, no matter how convenient the host — lane A lost nothing
  only because a wave defect accidentally stopped before the reset step.
  And a lane workspace is never a pristine source: never clone it, never
  treat its `main` as upstream truth — the validator cloned `/opt/aitbc`
  on the IDE host (a lane workspace carrying an unlanded train) and pushed
  18 unreviewed commits to main as a fast-forward before anyone noticed.
  Verify clones come from the forge, always; work happens in worktrees,
  always. The checkout you did not create has a role you did not choose.
- Use the project's venv interpreter for commits if hooks need it.
- Worktrees may lack submodules/`node_modules`/generated files — init what the
  tests need inside the worktree.
- **Worktree/clone cleanup is part of row closure** (operator ruling
  2026-12-25): when a row closes — verified, superseded, or abandoned —
  remove the worktrees and scratch clones your session created for it, on
  every host you created them on. A `git worktree remove` of a clean tree
  is safe by construction; for dirty trees inspect first, then unlock +
  `--force` only when the content is provably landed or worthless. Locked
  worktrees accumulate silently: one session's leftover is invisible to the
  next, and fleet /tmp partitions fill with dead verify clones. If your
  session is ending with rows still open, leave the worktree and say so in
  the handoff — the inheriting session owns the cleanup.

## 3. Implement + verify locally

- Match repo conventions; run the focused tests for the change.
- **Mutation-check pins** where the row calls for it: revert ONLY the fix hunk
  (never the test), confirm the new pin fails, restore, re-run green, and name
  the mutation in the verify post. A pin that fails for the wrong reason
  (import error, fixture breakage) does not count.
- Commit: conventional `type(scope): desc` with `Refs #<issue>` on its own
  line. Pre-commit hooks must pass — never `--no-verify`.

## 4. Verify on a second host (recommended)

Thin/local environments often lack installed deps. The pattern that works:

```bash
# local
git format-patch -1 --stdout > /tmp/<row>.patch
scp /tmp/<row>.patch <verify-host>:/tmp/<row>.patch
# verify host
cd /path/to/repo && git fetch origin -q
git worktree add --detach /tmp/verify<row> <base-sha>
cd /tmp/verify<row> && git apply /tmp/<row>.patch
<venv>/bin/python -m pytest <test files> -x -q
cd /path/to/repo && git worktree remove --force /tmp/verify<row> && git worktree prune
```

Bare system `python -m pytest` often dies on missing package installs; use the
project venv python.

## 5. Ledger + labels

```bash
python3 tools/comment.py ROW-ID "Coder: A — <what was done>; commit <sha>; tests: N passed; verdict: ready for verification"
# evidence >1500 chars: add --long (auto-chunks); secrets/hex guards apply
python3 tools/verify.py ...   # NO — that's the validator's tool
```

When done:

- The commit must be **fetchable**: if it isn't on the main branch, push it to
  a scratch ref first — `git push origin <sha>:refs/heads/verify-<ROW-ID>`.
  Never merge it; the validator fetches the object only.
- Set `state/needs-verify`, remove `state/working`/`state/held` (exclusive
  scope — do both in one step, read back).
- Update the single `Status:` comment if you keep one:
  `python3 tools/comment.py ROW-ID "Status: ..." --status`
- **Never close the issue.** `close_guard.py` will reopen it.

## 6. After `Validator: verified <sha>`

Coders do not push to main. The validator pushes the stamped sha
fast-forward. A patch-id-identical mechanical rebase is the validator's own
job — not a respin. Only a conflicting or patch-id-changing rebase comes back
to you: then rebase onto `origin/main` and re-post for verification — the sha
changes and needs a fresh stamp.

## 6a. Two traps that have bitten repeatedly

- **Generated artifacts do not compose under textual rebase.** When a repo
  carries generated files (docs meshes, generated MCP/tool modules, lockfiles)
  and your branch crosses another commit that regenerated them, the textual
  merge of two correct regenerations is not the correct regeneration of the
  combined tree. **After any rebase crossing a generation-touching commit,
  re-run the generator before pushing** — even when the rebase applied
  cleanly. Verify hooks will catch it, but only after you pushed.
- **`git commit --amend` after a failed hook folds work into the wrong
  commit.** When a pre-commit hook fails, the commit never happened — but the
  staging remains. A follow-up `git commit --amend` then rewrites the
  *previous* commit, silently folding your staged work into it. After a hook
  failure: fix, re-stage, and take a fresh `git commit` — never `--amend`
  unless you have first confirmed with `git log -1 --stat` exactly which
  commit you are rewriting. Hit twice in one afternoon across two lanes.

## 7. Live-fleet updates (when directed)

Serial, one host at a time, read dirty state first:

```bash
for h in host1 host2 host3; do ssh $h 'cd /repo && git status --porcelain | head'; done
# then per host: git fetch origin -q && git pull --ff-only origin main
# restart affected services, one host at a time
```

Untracked files that collide with incoming paths block the pull — diff the
local copy against `git show origin/main:<path>` first; move it aside rather
than deleting if it isn't yours.

## 8. Lane hygiene

- Scheduled reads (e.g. height gates, soak checks) stay on their own cadence —
  post scheduled reads, never act early.
- When a row's premise dies (already fixed, superseded), post the evidence
  comment anyway — resolved-on-main is a valid outcome.
- Dead-probe removal is part of the fix: throwaway debug instrumentation is
  removed in the same change or a named cleanup commit before
  `needs-verify`.
- A committed-and-pulled fix is not a live fix: compare service start times
  against the commit's landing time before claiming live behavior; record
  per-host SHAs in evidence.
- Rebase-skip duplicates: equivalent fixes land mid-flight under different
  SHAs. Detect supersession by content (`git cherry`, patch-id), never by
  branch ancestry alone.
- "N commits behind" overstates deploy debt — diff the delta; test-only
  commits don't make services stale.
- Use only your assigned worktree; uncommitted WIP blocks rebase — stash,
  never `reset --hard` over another lane's edits.
- Live mutations get a ledger note naming the mutation (host, unit, exact
  change) in the same step.
- `state/ready` must not linger on merged fixes — confirm the fix SHA is an
  ancestor of `origin/main` before treating a row as landed.

## Push failures: read WHERE the hook ran (learned 2026-12-25, lane D #5299)

A push rejection naming `hook id: shell-strict-mode` is **your local
pre-push hook chain**, not the forge. The repo's `.pre-commit-config.yaml`
runs `shell-strict-mode` (and friends) at `stages: [pre-commit, pre-push]`,
so `git push` can fail locally before anything reaches the server — and the
output format looks deceptively like a server rejection. The actual
server-side gate is exactly one thing: `00-verify-gate` on the gitea
container, which rejects **main pushes only** when commits lack the
`Verified-By:` trailer, with an explicit message saying so. Branches are
never server-rejected. Diagnosis order when a push fails: (1) does the
output mention `verify-gate`/`pre-receive` — server-side, main-only, the
trailer is missing; (2) does it mention `hook id:` — your local chain;
fix the local failure or push `--no-verify` with disclosure in the ledger,
never silently.
