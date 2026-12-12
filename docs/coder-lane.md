# Coder lane workflow — mechanics

How a coder row actually runs end to end. The rules live in
`docs/issue-ledger.md`; this file is the sequence. Commands assume
`LEDGER_REPO`/`LEDGER_CHECKOUT` are set and you run from the `tools/` dir's
parent (or use full paths).

## 1. Pick up the row

```bash
python3 tools/issue.py brief ROW-ID        # or #issue-number
```

Read HOLDS first (it overrides everything), then the row card, `next_action`,
`done_when`, `verify`, and the last ledger entries. Check for an existing
claim/`Prompt:` comment and prior commits (`git log --grep "Refs #<issue>"`)
before writing anything.

**Claim before investigating**: set `state/working` and remove
`state/ready`/`state/held` in the same step — a slow claim races other lanes.

```bash
tea api /repos/$LEDGER_REPO/issues/<n>/labels -X POST -d '{"labels":[<id of state/working>]}'
tea api /repos/$LEDGER_REPO/issues/<n>/labels/<id of state/ready> -X DELETE
# then READ THE ISSUE BACK — label writes are not trustworthy until verified
```

Label ids: resolve names→ids once (`tea api /repos/$LEDGER_REPO/labels` pages
of 50) and keep the map; on Gitea the issue-labels **POST is additive** and
**PUT replaces the whole set** (swagger: "Add a label" vs "Replace an
issue's labels") — use additive POST + per-label DELETE and avoid PUT
entirely: a whole-set replace silently drops any label the writer
forgot. Always read back.

## 2. Work in a dedicated worktree

```bash
cd /path/to/product-repo && git fetch origin
git worktree add --detach /path/to/worktrees/<task-name> origin/main
cd /path/to/worktrees/<task-name>
```

- Detached HEAD on current `origin/main`; never commit in the reference clone
  or another lane's worktree.
- Use the project's venv interpreter for commits if hooks need it.
- Worktrees may lack submodules/`node_modules`/generated files — init what the
  tests need inside the worktree.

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
