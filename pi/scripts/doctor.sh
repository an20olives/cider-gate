#!/bin/bash
# Check the gateway on the Pi. Usage: PUBLIC_URL=https://<pi>.<tailnet>.ts.net bash pi/scripts/doctor.sh
ok=0; say() { printf '%-24s %s\n' "$1" "$2"; }
systemctl is-active --quiet cider-gateway && say service active || { say service DOWN; ok=1; }
l=$(curl -s -o /dev/null -m 5 -w '%{http_code}' -X POST http://127.0.0.1:18443/mcp); say "local /mcp no auth" "$l (want 401)"; [ "$l" = 401 ] || ok=1
if [ -n "${PUBLIC_URL:-}" ]; then
  p=$(curl -s -o /dev/null -m 8 -w '%{http_code}' -X POST "$PUBLIC_URL/mcp"); say "public /mcp no auth" "$p (want 401)"; [ "$p" = 401 ] || ok=1
fi
tailscale funnel status 2>/dev/null | head -5
exit $ok
