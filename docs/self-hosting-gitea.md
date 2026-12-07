# Self-hosting Gitea for the agent-ledger workflow

This guide reproduces a proven setup: an **Incus system container** running
Debian 13 with Gitea (binary + systemd), PostgreSQL, and Redis — the same
shape used in production for this workflow. Adjust names/IPs to your host.

Total time: ~30–45 min plus image pull. Everything below runs as root inside
the container unless noted.

## 1. Create the Incus container

On the Incus host (user in the `incus` group, or `sudo incus`):

```bash
# pick a free IP on your bridge (example: 10.0.3.107 on lxcbr0)
incus --project <project> launch images:debian/13/cloud gitea \
  --vm=false \
  -c user.user-data="" \
  -d root,size=20GiB \
  -d eth0,ipv4.address=10.0.3.107

incus --project <project> start gitea
incus --project <project> exec gitea -- bash
```

Notes:

- Use the **cloud image** (`images:debian/13/cloud`) — it has cloud-init, but
  you can also pass `-c user.user-data` with an ssh key, or just use
  `incus exec` (no ssh needed inside).
- If you don't use Incus: any Debian 13 VM/container works — skip to §2 with
  console/root access.
- `-d eth0,ipv4.address=` pins a static IP on the bridge; omit it for DHCP.
- Profiles: a minimal container needs only `default`; add your own
  confinement/monitoring profiles as appropriate.

## 2. Packages

```bash
apt update && apt install -y git openssh-server curl ca-certificates \
  postgresql redis-server
```

- `postgresql` — Gitea DB (unix-socket auth, see §4).
- `redis-server` — cache/session/queue (optional but recommended; without it
  Gitea falls back to DB-backed internals).
- `openssh-server` — only if you want `git@gitea:` SSH clones; HTTPS alone
  works without it.

## 3. Gitea binary

Gitea ships as a single static binary — no build needed:

```bash
# pick a current release tag from https://dl.gitea.com/gitea/ (pin a version!)
GITEA_VER=1.25.4   # example — check for the latest stable
curl -fLO "https://dl.gitea.com/gitea/${GITEA_VER}/gitea-${GITEA_VER}-linux-amd64"
install -o git -g git -m 755 "gitea-${GITEA_VER}-linux-amd64" /usr/local/bin/gitea
# or the /srv/gitea layout used in production:
#   mkdir -p /srv/gitea && install -o git -g git -m 755 gitea-... /srv/gitea/gitea
```

Verify: `gitea --version`.

Create the service user and directories:

```bash
useradd --system --shell /bin/bash --comment "Gitea" --create-home --home-dir /home/git git
mkdir -p /var/lib/gitea/{data,log} /etc/gitea
chown -R git:git /var/lib/gitea /home/git
```

## 4. PostgreSQL + Redis

```bash
# postgres: peer auth over the unix socket is enough for a local gitea
sudo -u postgres psql <<'SQL'
CREATE USER git WITH PASSWORD 'CHANGE-ME-strong';
CREATE DATABASE gitea OWNER git;
SQL

systemctl enable --now postgresql redis-server
```

If `pg_hba.conf` doesn't allow password auth from the socket, either set a
password and use `HOST = 127.0.0.1:5432` with `SSL_MODE = disable`, or keep
`HOST = /run/postgresql` (unix socket, peer/trust auth as the `git` OS user —
create the DB role named `git` and no password is needed).

## 5. `/etc/gitea/app.ini`

```ini
APP_NAME = My Gitea
RUN_USER = git
WORK_PATH = /var/lib/gitea
RUN_MODE = prod

[database]
DB_TYPE  = postgres
HOST     = /run/postgresql          ; unix socket; or 127.0.0.1:5432 with a password
NAME     = gitea
USER     = git
; PASSWD  = CHANGE-ME                ; only for TCP host auth
SSL_MODE = disable

[repository]
ROOT = /var/lib/gitea/data/gitea-repositories

[server]
DOMAIN         = gitea.example.com  ; or the container IP if no DNS yet
HTTP_PORT      = 3000
ROOT_URL       = https://gitea.example.com/   ; adjust scheme/port for your proxy
HTTP_ADDR      = 0.0.0.0
DISABLE_SSH    = false              ; true if HTTPS-only
START_SSH_SERVER = false            ; let the system sshd own :22 instead
OFFLINE_MODE   = true
LFS_START_SERVER = true

[service]
DISABLE_REGISTRATION = true         ; invite-only: create users via CLI
REQUIRE_SIGNIN_VIEW    = true
REGISTER_EMAIL_CONFIRM = false
ENABLE_NOTIFY_MAIL     = false

[security]
INSTALL_LOCK = true
; If behind a reverse proxy:
; REVERSE_PROXY_TRUSTED_PROXIES = 10.0.3.1
; ALLOWED_HOST_LIST = external,10.0.3.1

[log]
MODE  = console
LEVEL = info
```

Minimal viable alternative: **SQLite** — set `DB_TYPE = sqlite3` and drop the
`[database]` HOST/NAME/USER lines; fine for a personal/small instance.

## 6. systemd unit

`/etc/systemd/system/gitea.service`:

```ini
[Unit]
Description=Gitea (Git with a cup of tea)
After=network.target postgresql.service redis-server.service

[Service]
Type=simple
User=git
Group=git
WorkingDirectory=/var/lib/gitea/
ExecStart=/usr/local/bin/gitea web --config /etc/gitea/app.ini
Restart=always
RestartSec=2s
Environment=USER=git HOME=/home/git GITEA_WORK_DIR=/var/lib/gitea

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl enable --now gitea
systemctl status gitea --no-pager
curl -s http://127.0.0.1:3000/api/v1/version
```

## 7. Create the admin user + first repo

`DISABLE_REGISTRATION = true` means users are CLI-created:

```bash
gitea admin user create --config /etc/gitea/app.ini \
  --username oib --password 'CHANGE-ME' --email you@example.com \
  --admin --must-change-password=false
```

Then either use the web UI, or the API with a token:

```bash
# as the user, create a token via the web UI (Settings → Applications)
# or mint one server-side:
sudo -u git /usr/local/bin/gitea --config /etc/gitea/app.ini \
  --work-path /var/lib/gitea admin user generate-access-token \
  --username oib --token-name cli --scopes all
```

Create the ledger repo (private):

```bash
curl -X POST -H "Authorization: token <TOKEN>" -H 'Content-Type: application/json' \
  -d '{"name":"agent-ledger","private":true}' \
  http://<container-ip>:3000/api/v1/user/repos
```

## 8. Point your tooling at it

On the machine running the agent lanes:

```bash
tea login add --name gitea --url http://<container-ip>:3000 --token <TOKEN>
cd <any-git-checkout>
export LEDGER_REPO=oib/agent-ledger
export LEDGER_CHECKOUT=/path/to/checkout
python3 tools/bootstrap_labels.py --dry-run && python3 tools/bootstrap_labels.py
```

If you put Gitea behind a reverse proxy with TLS (recommended for anything
beyond LAN), set `ROOT_URL`/`DOMAIN` accordingly, add the proxy IP to
`REVERSE_PROXY_TRUSTED_PROXIES`, and use the `https://` URL in `tea login`.

## 9. Operations cheatsheet

```bash
systemctl restart gitea           # after app.ini changes
journalctl -u gitea -f            # logs
incus --project <p> exec gitea    # shell into the container
gitea admin user list --config /etc/gitea/app.ini
# backups: /var/lib/gitea/data (repos, db dumps via pg_dump) + /etc/gitea/app.ini
```

Gotchas learned in production:

- `EnvironmentFile=`/app.ini: comments must be on their own line — inline `#`
  becomes part of the value.
- Gitea writes its own sshd config for git-over-ssh on :22 by default;
  `START_SSH_SERVER=false` + system sshd is the cleaner container pattern —
  then add the user's key to `/home/git/.ssh/authorized_keys` (or use HTTPS
  with tokens, which is what the workflow tooling prefers anyway).
- nginx rate limits: if you front Gitea with nginx, keep the per-IP limit
  generous or the ledger tools' retries will dominate traffic — the tools
  already pace and retry 503s, but a 2 r/s cap makes `issue.py queue` slow.
