#!/bin/bash
# Tests for power_guard.sh `decide`. Run: bash mac/power/test_power_guard.sh
DIR="$(cd "$(dirname "$0")" && pwd)"
fail=0
check() { # name expected input
  got="$(bash "$DIR/power_guard.sh" decide "$3" 2>&1)"
  if [ "$got" = "$2" ]; then echo "ok   $1"; else echo "FAIL $1: expected '$2' got '$got'"; fail=1; fi
}
check "AC power -> 1"      1 "Now drawing from 'AC Power'"
check "Battery -> 0"       0 "Now drawing from 'Battery Power'"
check "Empty -> 0"         0 ""
check "Garbled -> 0"       0 "zzz Battery AC maybe"
check "UPS -> 0"           0 "Now drawing from 'UPS Power'"
exit $fail
