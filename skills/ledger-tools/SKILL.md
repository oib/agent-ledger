---
name: ledger-tools
description: Mechanical traps in the agent-ledger tooling — comment.py guards, tea/Gitea label-write shapes, read-back verification, commit wrappers, verify refs. Load before any ledger write.
category: software-development
---

# Ledger tooling — mechanical traps

Every rule here was learned from a real accident. The read-back catches
every wrong shape — but only if you do it.

## comment.py

- Refuses: secrets, bare 64-hex (use `--allow-hex` for public hashes),
  idle comments ("idle"/"ack"/"waiting"), bodies >1500 chars without
  `--long` (which auto-chunks into `(part i/n)`).
- File input: `python3 tools/comment.py <ROW> --file /tmp/x.md`.
  **Never** pass the file PATH as a positional argument — that posts the
  literal path string as the comment. This has happened more than once.
- Env needed: `LEDGER_REPO`, `LEDGER_CHECKOUT`, `LEDGER_GITEA_LOGIN`
  (the lane's bot login — writes carry the lane identity).
- The one `Status:` comment: `--status` edits in place. Everything else
  is append-only — never edit or delete ledger history.

## tea / Gitea label writes — the accident-prone surface

**Label ADD** (additive, correct form):
```
tea api -l <login> -X POST repos/<o>/<r>/issues/<n>/labels -F 'labels=[<id>]'
```
- Only the bracket-array form `-F 'labels=[<id>]'` applies.
  `-f` sends strings the API ignores; `-F labels=<id>` is rejected;
  `-F labels[]=<id>` returns apparent success but applies NOTHING.
- Use label IDs, never names. IDs per repo:
  `tea api 'repos/<o>/<r>/labels?limit=100'` once, then cache — **the list
  endpoint paginates** (default page size 50) and owner/* labels often sit
  on page 2. An unpaginated lookup silently returns empty, the POST then
  carries an empty/invalid id and silently no-ops — the read-back is the
  only thing that catches it. Passing `labels=[]` looks exactly like
  success.

**Label REMOVE** (per-label, correct form):
```
tea api -l <login> -X DELETE repos/<o>/<r>/issues/<n>/labels/<id>
```
- **NEVER DELETE the collection endpoint** (`.../issues/<n>/labels`) —
  it wipes ALL the row's labels. This has happened; restoration required
  knowing the prior set. Capture the current label list BEFORE any label
  write, every time. The trap in practice: a per-label DELETE whose id
  variable came back EMPTY (paginated lookup missed) collapses the URL
  to `.../labels/` — the collection wipe. Never run any label mutation
  with an empty id; abort and re-look-up (try `page=1/2` explicitly —
  `limit=` alone may not lift the page cap). Recovery if it happens: the
  issue timeline endpoint records the label set (`.../issues/<n>/timeline`,
  events typed `label`) — the simultaneous removals at one timestamp ARE
  the wiped set.
- PUT replaces the whole set — silently drops forgotten labels. Prefer
  additive POST + per-label DELETE.

**Read-back is mandatory**: after every write, GET the issue and print
the resulting labels/state. POSTs can fail silently (form-encoding),
DELETEs can hit the wrong target. The write is not done until the
read-back shows the intended end state.

## Push verification — refs-verified means read back

- A push claim requires `git ls-remote origin <ref>` output in evidence.
  Objects fetchable BY SHA alone are not pushed work — commit objects
  can be retrievable without any ref pointing at them.
- Verify refs: `git push origin <sha>:refs/heads/verify-<ROW>`, then
  ls-remote read-back. One canonical ref per row.

## Commit wrappers

- Where the project provides one (e.g. `git-vcommit`), use it — pre-commit
  hooks run for minutes; backgrounding/interleaving makes a no-op commit
  look exactly like a landed one. The wrapper's verdict line is the only
  truth: `<sha>` means HEAD moved, failure means it did not. Never chain
  past a bare `git commit` trusting hooks.
- Server-side verify-gates may require trailers (e.g. `Verified-By:`) —
  a pre-receive rejection naming the missing trailer means amend + re-sign,
  not force anything.

## Worktrees

- Lanes share clones on the same host. NEVER work or checkout in a shared
  clone — branch switches under another session are a real incident class.
  Always `git worktree add` a dedicated detached worktree.
- Verify worktrees inherit the parent clone's config; per-worktree config
  needs `extensions.worktreeConfig` repo-wide + `git config --worktree`.
- Clean up worktrees and basetemp scratch when verification closes — with
  `git worktree remove` / `git worktree prune`, not bare `rm -rf` (a deleted
  worktree directory leaves dangling admin entries in the parent clone).
  This is a close-time duty, not optional hygiene: node2's /nvme-tmp in Dec
  2026 held 103 sedimented lane directories precisely because it is treated
  as optional. A row is not closed-clean until its scratch is gone.

## sqlite probe trap

`sqlite3 <path>` silently CREATES an empty db on a wrong path — verify
the path before probing, or your "empty result" is an artifact.
