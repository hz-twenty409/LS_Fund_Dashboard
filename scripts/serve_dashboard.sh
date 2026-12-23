#!/usr/bin/env bash
# serve_dashboard.sh — ensure the strategy dashboard is served and publicly reachable.
# Durable path: systemd user units paper-dash.service (http.server :8899), paper-dash-tunnel.service,
# and paper-dash-local.service (http.server :8901, 127.0.0.1 only - the laptop-boot localhost URL).
# Quick-tunnel hostnames change on restart; the current URL is in memory/market/dashboard_url.txt.
set -uo pipefail
WS=/home/hanzhong/.openclaw/workspace
URLFILE="$WS/memory/market/dashboard_url.txt"
systemctl --user enable --now paper-dash.service paper-dash-tunnel.service paper-dash-local.service >/dev/null 2>&1 || true
for i in $(seq 1 40); do
  U=$(head -1 "$URLFILE" 2>/dev/null || true)
  if [ -n "$U" ]; then
    code=$(curl -s -m 8 -o /dev/null -w '%{http_code}' "$U/paper-pnl.html" || true)
    if [ "$code" = "200" ]; then echo "dashboard live: $U/paper-pnl.html"; exit 0; fi
  fi
  sleep 3
done
echo "dashboard not reachable yet; check: systemctl --user status paper-dash paper-dash-tunnel"
exit 1
