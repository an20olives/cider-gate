#!/bin/bash
# Run ON THE PI as root. Logs Mac bridge reachability every 5s to /var/log/ciderpress/probe.log
#   sudo nohup bash probe-mac.sh >/dev/null 2>&1 &     stop: sudo pkill -f probe-mac.sh
MAC=${MAC:?set MAC to the Mac Tailscale IP}; LOG=/var/log/ciderpress/probe.log
TOK=$(cat /etc/ciderpress/mac_token)
mkdir -p /var/log/ciderpress
INIT='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"probe","version":"0"}}}'
while true; do
  a=$(curl -s -o /dev/null -m 4 -w '%{http_code}' -X POST "http://$MAC:8765/mcp")
  b=$(curl -s -o /dev/null -m 4 -w '%{http_code}' -X POST -H "Authorization: Bearer $TOK" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' -d "$INIT" "http://$MAC:8765/mcp")
  echo "$(date +%Y-%m-%dT%H:%M:%S) noauth=$a auth=$b" >> $LOG
  sleep 5
done
