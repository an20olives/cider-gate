#!/bin/bash
# Keep the Mac awake with the lid closed ONLY while on AC power.
#   power_guard.sh decide "<pmset -g batt output>"  -> prints 1 (stay awake) or 0 (allow sleep)
#   power_guard.sh apply                            -> sets pmset disablesleep if it differs (needs root)
# Fail safe: anything other than a clear "AC Power" means 0.

decide() {
  case "$1" in
    *"Now drawing from 'AC Power'"*) echo 1 ;;
    *) echo 0 ;;
  esac
}

apply() {
  local want current
  want="$(decide "$(/usr/bin/pmset -g batt 2>/dev/null)")"
  current="$(/usr/bin/pmset -g 2>/dev/null | awk '/SleepDisabled/ {print $2}')"
  current="${current:-0}"
  if [ "$want" != "$current" ]; then
    /usr/bin/pmset -a disablesleep "$want"
    logger -t ciderpress-power "disablesleep $current -> $want"
  fi
}

case "$1" in
  decide) decide "$2" ;;
  apply) apply ;;
  *) echo "usage: $0 decide <text> | apply" >&2; exit 2 ;;
esac
