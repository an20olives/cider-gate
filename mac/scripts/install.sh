#!/bin/bash
# Idempotent installer for the Cider Press Mac node (user-level parts only; no sudo).
#   - Keychain bridge token (created once)  - CiderPress.app (menu bar) in ~/Applications
#   - bridge app in ~/Library/Application Support/CiderPress  - LaunchAgents for both
# Power guard needs root: see docs / README runbook (sudo steps are run by hand).
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
LABEL=com.ciderpress.bridge
MENU_LABEL=com.ciderpress.menubar

if ! security find-generic-password -s cider-press -a bridge-token >/dev/null 2>&1; then
  security add-generic-password -s cider-press -a bridge-token -w "$(openssl rand -hex 32)" -U
  echo "created Keychain item cider-press/bridge-token"
fi

SUPPORT="$HOME/Library/Application Support/CiderPress"
mkdir -p "$SUPPORT"; chmod 700 "$SUPPORT"
if [ -n "${CIDER_APPROVAL_ORIGIN:-}" ]; then printf '%s\n' "$CIDER_APPROVAL_ORIGIN" > "$SUPPORT/approval_origin"; fi
[ -s "$SUPPORT/approval_origin" ] || echo "note: no approval origin set; run with CIDER_APPROVAL_ORIGIN=https://<pi>.<tailnet>.ts.net:10003 to enable passkey approvals" >&2

bash "$REPO/mac/app/build.sh"
mkdir -p "$HOME/Applications" "$HOME/Library/Logs/CiderPress" "$HOME/Library/LaunchAgents"
rm -rf "$HOME/Applications/CiderPress.app" "$SUPPORT/CiderPress.app"
cp -R "$REPO/mac/app/build/CiderPress.app" "$HOME/Applications/"
cp -R "$REPO/mac/app/build/bridge/CiderPress.app" "$SUPPORT/"

for l in "$LABEL" "$MENU_LABEL"; do
  agent="$HOME/Library/LaunchAgents/$l.plist"
  sed "s#__HOME__#$HOME#g" "$REPO/mac/launchd/$l.plist.template" > "$agent"
  plutil -lint "$agent"
  launchctl bootout "gui/$UID/$l" 2>/dev/null || true
  # bootout returns before the job is gone; bootstrap fails until it is
  for _ in $(seq 20); do launchctl print "gui/$UID/$l" >/dev/null 2>&1 || break; sleep 0.5; done
  launchctl bootstrap "gui/$UID" "$agent"
done
echo "installed. logs: ~/Library/Logs/CiderPress/bridge.log"
