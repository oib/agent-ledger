# Debian packages

Two different machines need two different sets. Both are plain `apt install`
on Debian 13 (trixie); adjust for your release.

## A. The forge container (Gitea host)

Required:

```bash
apt update && apt install -y \
  git \
  curl ca-certificates \
  postgresql \
  redis-server \
  openssh-server
```

| package | why |
|---|---|
| `git` | Gitea shells out to git for every clone/fetch/push; also `git-lfs` if you enable LFS (`git-lfs` package, optional) |
| `curl` `ca-certificates` | fetching the Gitea binary, API checks, outbound HTTPS |
| `postgresql` | the ledger database — the production setup uses PG over the unix socket (`HOST = /run/postgresql` in `app.ini`); **SQLite works too** if you drop this and set `DB_TYPE = sqlite3` |
| `redis-server` | Gitea cache + session + queue (`[cache]`/`[session]`/`[queue]` in `app.ini`); optional — Gitea falls back to internals, but it's one package and removes a bottleneck |
| `openssh-server` | only for `git@gitea:` SSH clones; **optional** — HTTPS + tokens is what the ledger tooling uses anyway |

Not needed: `nginx`/`apache` (put a reverse proxy only if you want TLS — Caddy/nginx are separate choices), `docker`, build tools (the Gitea binary is static).

Optional but useful on the forge host:

```bash
apt install -y postgresql-client   # pg_dump for backups
apt install -y git-lfs             # only if you use Git LFS
```

## B. The agent-lane host(s) (where coders/validator/director run)

Required:

```bash
apt update && apt install -y \
  git \
  python3 python3-yaml \
  openssh-client \
  curl ca-certificates
```

| package | why |
|---|---|
| `git` | worktrees, fetch/push, `Refs #n` commits — the whole workflow is git-shaped |
| `python3` | all of `tools/` are Python 3 stdlib + one exception below |
| `python3-yaml` | **`rowcard.py` requires PyYAML** — without it every tool that touches the row card exits immediately |
| `openssh-client` | `ssh`/`scp` to deploy hosts, `git pull` over SSH if you use it |
| `curl` `ca-certificates` | health checks, API probing, downloading `tea` |

`tea` itself is **not** a Debian package — install the release binary:

```bash
# https://dl.gitea.com/tea/ — pick a version, verify, install to ~/.local/bin
curl -fLO https://dl.gitea.com/tea/<ver>/tea-<ver>-linux_amd64
install -m 755 tea-<ver>-linux_amd64 ~/.local/bin/tea
tea login add --name gitea --url https://<forge> --token <tok>
```

For GitHub-only lanes, `gh` is also a single binary (`cli.github.com`), no apt
package required.

### Optional, by role

| need | package(s) |
|---|---|
| run the project's test suite | whatever the project needs — typically `python3-venv`/`python3-pip` + the project venv, `pytest` inside it |
| contract tests (Foundry) | not apt — `foundryup` installs `forge`/`cast`/`anvil` to `~/.foundry` |
| Node projects | `nodejs` `npm` from NodeSource or nodesource setup — distro `npm` is often stale |
| `close_guard.py` from cron | nothing extra — it is stdlib-only (`fcntl`, `json`, `urllib`-free: it shells to `tea`) |
| editing/agent CLIs | your editor/agent tooling — out of scope here |

## Minimal footprints

- **Forge only, SQLite, no SSH, no Redis**: `git curl ca-certificates`
  (+ `postgresql`/`redis-server` only if you want the production shape).
- **Read-only lane** (brief/queue/comments): `python3 python3-yaml git tea` —
  no ssh client needed if you never touch deploy hosts.
- **Coder lane**: the full set B plus the project's own toolchain.

## Verify the install

```bash
# forge container
gitea --version && systemctl is-active gitea postgresql redis-server
curl -s http://127.0.0.1:3000/api/v1/version

# lane host
python3 -c "import yaml; print('pyyaml ok')"
tea --version && tea logins
cd <checkout> && git status --porcelain | head -1   # any clean checkout works for tea api
```
