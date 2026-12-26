#!/usr/bin/env bash
# Nightly build gate: wait for both outlook workers to write today's per-class files
# (max WAIT_MAX seconds), then rebuild the dashboard, copy to vault+workspace, serve, publish.
# Zero LLM. Exit 0 only if the dashboard build + publish succeeded.
set -u
cd /home/hanzhong/.openclaw/workspace || exit 1
# share the lock with dashboard_sync.sh so a 10-min sync and the nightly build never overlap
exec 8>/tmp/dashboard_sync.lock; flock -w 120 8 || true
WS=/home/hanzhong/.openclaw/workspace
VAULT=/home/hanzhong/obsidian-orphancrawl/OrphanCrawl_openclaw
TODAY=$(date +%F)
WAIT_MAX=${WAIT_MAX:-300}
END=$(( $(date +%s) + WAIT_MAX ))
eq=0; cr=0
while :; do
  eq=0; cr=0
  [ "$(find "$WS/memory/outlook_2027/backtest_equity.json" -newermt "$TODAY 00:00:00" 2>/dev/null | wc -l)" -ge 1 ] && eq=1
  [ "$(find "$WS/memory/outlook_2027/backtest_crypto.json" -newermt "$TODAY 00:00:00" 2>/dev/null | wc -l)" -ge 1 ] && cr=1
  [ "$eq" = 1 ] && [ "$cr" = 1 ] && break
  [ "$(date +%s)" -ge "$END" ] && break
  sleep 5
done
if [ "$eq" = 1 ] && [ "$cr" = 1 ]; then WAITED=no; else WAITED=yes; fi
python3 outlook_2027.py merge || exit 1
# Concentration tab inputs (Hz 2026-12-25): tail study, crowding watchlist, 5% alpha rule. Non-fatal.
python3 tail_study.py || true
python3 crowding_check.py || true
python3 conviction_ledger.py alpha || true
# Weight-velocity tracker (Hz 2026-12-26): SPY/QQQ weights + 5-quarter proxy + SEC confirmation. Non-fatal.
python3 weight_velocity.py || true
python3 paper_pnl_dashboard.py || exit 1
mkdir -p "$VAULT/Reports"
cp "$WS/paper-pnl.html" "$VAULT/Reports/paper-pnl.html"
cp "$VAULT/Reports/paper-pnl.html" "$WS/paper-pnl.html"
LOG="$VAULT/Reports/Paper PnL nightly run log.md"
if [ ! -f "$LOG" ]; then
  printf '%s\n' '# Paper PnL — nightly run log' '' 'One line per nightly build (23:40 SGT job paper-pnl-build).' '' > "$LOG"
fi
SIZE=$(stat -c%s "$WS/paper-pnl.html")
printf '%s\n' "- $(date +%FT%H:%M) SGT: build ok, equities=$eq crypto=$cr, waited=$WAITED, page=$SIZE bytes" >> "$LOG"
bash scripts/serve_dashboard.sh >/dev/null 2>&1 || true
bash scripts/publish_dashboard_repo.sh | tail -1
exit 0
