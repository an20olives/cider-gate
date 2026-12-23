#!/bin/bash
# Run ON THE PI as root, from a copy of this repo:  sudo bash pi/scripts/install.sh
# The VAPID key for push notifications IS created here (once). Set CIDER_APPROVAL_ORIGIN in gateway.env.
# Secrets are NOT created here: put mac_token, google_client_id, google_client_secret in /etc/ciderpress yourself.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
SRC="$(cd "$(dirname "$0")/../.." && pwd)"
id ciderpress >/dev/null 2>&1 || useradd --system --home /var/lib/ciderpress --shell /usr/sbin/nologin ciderpress
install -d -o root -g ciderpress -m 750 /etc/ciderpress
[ -f /etc/ciderpress/jwt_key ] || { openssl rand -hex 32 > /etc/ciderpress/jwt_key; }
for f in mac_token google_client_id google_client_secret; do
  [ -s "/etc/ciderpress/$f" ] || { echo "missing /etc/ciderpress/$f (create it yourself, 0640 root:ciderpress)" >&2; exit 1; }
done
[ -f /etc/ciderpress/gateway.env ] || { echo "create /etc/ciderpress/gateway.env with CIDER_MAC_URL, CIDER_PUBLIC_URL, CIDER_ALLOWED_EMAIL" >&2; exit 1; }
[ -f /etc/ciderpress/ntfy_topic ] || { echo "cider-$(openssl rand -hex 12)" > /etc/ciderpress/ntfy_topic; }
if [ -f "$SRC/personal/personal.toml" ]; then install -m 640 -o root -g ciderpress "$SRC/personal/personal.toml" /etc/ciderpress/personal.toml; fi
if [ -f "$SRC/personal/reminders_system.md" ]; then install -m 640 -o root -g ciderpress "$SRC/personal/reminders_system.md" /etc/ciderpress/reminders_system.md; fi
chown root:ciderpress /etc/ciderpress/*; chmod 640 /etc/ciderpress/*
mkdir -p /opt/ciderpress && rsync -a --delete --exclude .venv --exclude .git "$SRC/pi" /opt/ciderpress/
( cd /opt/ciderpress/pi/gateway && python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q . ) \
  || { echo "pip install failed" >&2; exit 1; }
/opt/ciderpress/pi/gateway/.venv/bin/python -c "from cider_gateway.push import ensure_vapid_key; ensure_vapid_key('/etc/ciderpress/vapid_private')"
chown root:ciderpress /etc/ciderpress/vapid_private; chmod 640 /etc/ciderpress/vapid_private
chown -R root:root /opt/ciderpress
install -m 644 "$SRC/pi/systemd/cider-gateway.service" "$SRC/pi/systemd/cider-watch.service" /etc/systemd/system/
systemctl daemon-reload && systemctl enable cider-gateway cider-watch && systemctl restart cider-gateway cider-watch
sleep 3; systemctl --no-pager --lines=5 status cider-gateway || true
