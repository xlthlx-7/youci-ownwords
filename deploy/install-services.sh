#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo 'Run as root'; exit 1; fi
cd "$(dirname "$0")"
command -v uv >/dev/null
command -v caddy >/dev/null
id ownwords >/dev/null 2>&1 || useradd --system --home-dir /var/lib/ownwords --shell /usr/sbin/nologin ownwords
id caddy >/dev/null 2>&1 || useradd --system --home-dir /var/lib/caddy --shell /usr/sbin/nologin caddy
install -d -m 755 /opt/ownwords /opt/ownwords/releases /opt/ownwords/models /opt/ownwords/tools /opt/ownwords/python /etc/caddy
install -d -m 700 -o ownwords -g ownwords /var/lib/ownwords
install -d -m 700 -o caddy -g caddy /var/lib/caddy
install -d -m 700 /etc/ownwords /var/lib/ownwords-deploy
if [[ ! -f /etc/ownwords/app.env ]]; then install -m 600 server.env.example /etc/ownwords/app.env; fi
if [[ ! -f /etc/ownwords/public-ip ]]; then printf '%s\n' '121.43.242.50' >/etc/ownwords/public-ip; fi
install -m 755 ownwords-deploy.py /usr/local/sbin/ownwords-deploy
install -m 755 ownwords-admin.py /usr/local/sbin/ownwords-admin
for name in ownwords-api.service ownwords-worker.service ownwords-update.service ownwords-update.timer ownwords-backup.service ownwords-backup.timer caddy.service; do
 install -m 644 "$name" "/etc/systemd/system/$name"
done
install -m 644 Caddyfile /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl enable ownwords-api.service ownwords-worker.service caddy.service ownwords-backup.timer
systemctl start caddy.service
# Auto-update is enabled only after the first release has passed its health checks.
echo 'Services installed. Deploy the first release before enabling the update timer.'
