# tea / forge API notes

The tools shell out to **`tea`** (the Gitea CLI) for all forge writes. `tea`
must run inside a git checkout (`LEDGER_CHECKOUT`); the API paths are absolute
(`/repos/<owner>/<repo>/...`) so any checkout on the same forge works.

Install: <https://gitea.com/gitea/tea> — `tea login add --name <n> --url
<forge> --token <tok>` (no `--user` flag). Verify with `tea logins` /
`tea whoami` inside a checkout.

## Writes are not trustworthy until read back

`tea` write commands can silently fail or drop fields. After EVERY write
(issue, label, comment, close) read the object back via `tea api` and compare.
Observed failure modes:

- `tea issues create -L <label>` can drop the label silently → add label ids
  via `POST /repos/{o}/{r}/issues/<n>/labels` with `{"labels":[<ids>]}`.
- Label lists paginate at 50 — `tea labels ls` / the labels API return page 1
  only; check every page before concluding a label doesn't exist (duplicate
  names happen; always write by **id**, never by name).
- `tea api -f key=value` sends strings — numeric/boolean fields need `-F` or
  raw `-d '{"index":3809}'` JSON, or the API rejects the type.

## Label writes — the dangerous endpoint

- `DELETE /issues/{n}/labels` (no id) **ignores the body and wipes ALL
  labels**. Never call it.
- `DELETE /repos/{o}/{r}/labels/{id}` deletes the label **definition
  repo-wide** — every issue loses it. Remove issue labels only via
  `DELETE /issues/{n}/labels/<id>`.
- `POST /issues/{n}/labels` **replaces the whole set** — send every label the
  issue should keep, or add one label at a time and read back.
- `state/*` is an exclusive scope by convention: keep at most one `state/*`
  label per issue. Gitea does not enforce it — the tools and reviewers do.

## Issue dependencies

- `POST /repos/{o}/{r}/issues/<n>/dependencies` body MUST include all three
  fields: `{"index":<dep-issue-number>,"owner":"o","repo":"r"}` — the json tag
  for the repo is `repo`, not `name`. Omitting them makes the handler look
  cross-repository and fail confusingly.
- `DELETE` takes the same body on the collection path — there is no
  `/dependencies/<n>` sub-resource on older Gitea.
- The forge refuses to close an issue with open dependencies.

## Rate limits

Gitea behind nginx commonly enforces ~2 req/s per IP. `ledger_config.tea()`
retries through 503 HTML pages with backoff; `issue.py queue` and
`close_guard.py` also pace calls (~0.4 s). If you write your own loops, pace
them too.

## Lane bot logins

Ledger writes should be attributable to lanes. Create bot accounts (or users)
per lane, register each as a `tea` login, and export
`LEDGER_GITEA_LOGIN=<login>` — `ledger_config` passes it as `tea api
--login`. `audit`/webhook consumers then see the lane, not a shared user.

## GitHub adaptation

`tea` is Gitea-only. On GitHub the same workflow runs on `gh api`:

- Issues/comments/labels: `gh api repos/{o}/{r}/issues/...` — same REST shape.
- Label writes: `gh api -X POST repos/{o}/{r}/issues/<n>/labels -f 'labels[]=<name>'`
  **adds** labels (GitHub has no replace-set semantics — safer than Gitea).
- Issue dependencies don't exist on GitHub — use `Blocked by: #n` in the body
  plus a `deps` checklist comment, or sub-issues where available.
- `state/verified`-style enforcement needs a GitHub Action or the same
  `close_guard.py` pattern pointed at `gh api`.

The tools are written against `tea`; a GitHub port means swapping
`ledger_config.tea()` for a `gh api` wrapper — the REST payloads are close
enough that this is a small change.
