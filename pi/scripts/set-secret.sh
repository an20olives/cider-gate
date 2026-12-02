#!/bin/bash
# Store one secret on the Pi without echoing it.  Usage (on the Pi): sudo bash set-secret.sh <name>
# name: google_client_id | google_client_secret | mac_token
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
case "${1:-}" in google_client_id|google_client_secret|mac_token) ;; *) echo "usage: $0 google_client_id|google_client_secret|mac_token" >&2; exit 2;; esac
install -d -m 750 /etc/ciderpress
read -rsp "Paste $1 (hidden), then press Return: " v; echo
[ -n "$v" ] || { echo "empty, nothing saved" >&2; exit 1; }
( umask 027; printf '%s\n' "$v" > "/etc/ciderpress/$1" )
echo "saved /etc/ciderpress/$1 ($(wc -c < "/etc/ciderpress/$1") bytes)"
