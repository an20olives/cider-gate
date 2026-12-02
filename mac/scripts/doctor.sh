#!/bin/bash
# Status check for the Mac node. Exit 0 only if everything is healthy.
ok=0; say() { printf '%-22s %s\n' "$1" "$2"; }
batt=$(pmset -g batt | head -1); say power "$batt"
sd=$(pmset -g | awk '/SleepDisabled/ {print $2}'); say SleepDisabled "${sd:-0}"
ip=$(/sbin/ifconfig -a | awk '/inet 100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\./ {print $2; exit}'); [ -n "$ip" ] && say tailscale "$ip" || { say tailscale DOWN; ok=1; }
if [ -n "$ip" ]; then
  tok=$(security find-generic-password -s cider-press -a bridge-token -w 2>/dev/null)
  c1=$(curl -s -o /dev/null -m 5 -w '%{http_code}' -X POST "http://$ip:8765/mcp"); say "bridge no-token" "$c1 (want 401)"
  [ "$c1" = 401 ] || ok=1
  c2=$(curl -s -o /dev/null -m 5 -w '%{http_code}' -X POST -H "Authorization: Bearer $tok" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"doctor","version":"0"}}}' "http://$ip:8765/mcp"); say "bridge with token" "$c2 (want 200)"
  [ "$c2" = 200 ] || ok=1
fi
exit $ok
