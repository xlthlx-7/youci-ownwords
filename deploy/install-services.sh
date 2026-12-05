#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo 'Run as root'; exit 1; fi
cd "$(dirname "$0")"
command -v uv >/dev/null
command -v nginx >/dev/null
id ownwords >/dev/null 2>&1 || useradd --system --home-dir /var/lib/ownwords --shell /usr/sbin/nologin ownwords
install -d -m 755 /opt/ownwords /opt/ownwords/releases /opt/ownwords/models /opt/ownwords/tools /opt/ownwords/python /var/www/ownwords-acme
install -d -m 700 -o ownwords -g ownwords /var/lib/ownwords
install -d -m 700 /etc/ownwords /var/lib/ownwords-deploy
if [[ ! -f /etc/ownwords/app.env ]]; then install -m 600 server.env.example /etc/ownwords/app.env; fi
if [[ ! -f /etc/ownwords/public-ip ]]; then printf '%s\n' '121.43.242.50' >/etc/ownwords/public-ip; fi
install -m 755 ownwords-deploy.py /usr/local/sbin/ownwords-deploy
install -m 755 ownwords-admin.py /usr/local/sbin/ownwords-admin
for name in ownwords-api.service ownwords-worker.service ownwords-update.service ownwords-update.timer ownwords-backup.service ownwords-backup.timer ownwords-cert-renew.service ownwords-cert-renew.timer; do
 install -m 644 "$name" "/etc/systemd/system/$name"
done
if [[ -f /etc/letsencrypt/live/ownwords-ip/fullchain.pem ]]; then
 install -m 644 nginx.conf /etc/nginx/sites-available/ownwords
else
 install -m 644 nginx-http.conf /etc/nginx/sites-available/ownwords
fi
rm -f /etc/nginx/sites-enabled/default
ln -sfn /etc/nginx/sites-available/ownwords /etc/nginx/sites-enabled/ownwords
nginx -t
systemctl daemon-reload
systemctl enable ownwords-api.service ownwords-worker.service nginx.service ownwords-backup.timer ownwords-cert-renew.timer
systemctl restart nginx.service
# Auto-update is enabled only after the first release has passed its health checks.
echo 'Services installed. Deploy the first release before enabling the update timer.'
