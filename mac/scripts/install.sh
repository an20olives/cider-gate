#!/bin/bash
# Idempotent installer for the Cider Press Mac node (user-level parts only; no sudo).
#   - Keychain bridge token (created once)  - CiderPress.app in ~/Applications  - LaunchAgent
# Power guard needs root: see docs / README runbook (sudo steps are run by hand).
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
LABEL=com.ciderpress.bridge
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"

if ! security find-generic-password -s cider-press -a bridge-token >/dev/null 2>&1; then
  security add-generic-password -s cider-press -a bridge-token -w "$(openssl rand -hex 32)" -U
  echo "created Keychain item cider-press/bridge-token"
fi

bash "$REPO/mac/app/build.sh"
mkdir -p "$HOME/Applications" "$HOME/Library/Logs/CiderPress" "$HOME/Library/LaunchAgents"
rm -rf "$HOME/Applications/CiderPress.app"
cp -R "$REPO/mac/app/build/CiderPress.app" "$HOME/Applications/"
sed "s#__HOME__#$HOME#g" "$REPO/mac/launchd/$LABEL.plist.template" > "$AGENT"
plutil -lint "$AGENT"

launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$UID" "$AGENT"
echo "installed. logs: ~/Library/Logs/CiderPress/bridge.log"
