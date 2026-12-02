#!/bin/bash
# Installs the keep-awake guard. Run with sudo:  sudo bash mac/scripts/install-power.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
D="/Library/Application Support/CiderPress"
install -d -o root -g wheel -m 755 "$D"
install -o root -g wheel -m 755 "$REPO/mac/power/power_guard.sh" "$D/power_guard.sh"
install -o root -g wheel -m 644 "$REPO/mac/launchd/com.ciderpress.powerguard.plist" /Library/LaunchDaemons/
launchctl bootout system/com.ciderpress.powerguard 2>/dev/null || true
launchctl bootstrap system /Library/LaunchDaemons/com.ciderpress.powerguard.plist
pmset -a displaysleep 5
echo "installed. SleepDisabled now: $(pmset -g | awk '/SleepDisabled/ {print $2}')"
echo "undo: sudo launchctl bootout system/com.ciderpress.powerguard && sudo pmset -a disablesleep 0"
