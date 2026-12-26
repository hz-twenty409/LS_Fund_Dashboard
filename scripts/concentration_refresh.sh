#!/usr/bin/env bash
# concentration_refresh.sh — 0-LLM refresh of the Concentration tab (Hz 2026-12-25).
# Recomputes the three mechanical inputs of the tab: the tail study (SPY day concentration +
# random-basket cross-section), the crowding check (watchlist distance from 52w high, fetches
# only what is missing) and the pre-registered 5% alpha-sleeve rule. Then rebuilds the
# dashboard, copies it to vault+workspace, serves and publishes the repo.
# Triggered by the concentration-tab-refresh automation (script/command payload, no model).
set -u
WS=/home/hanzhong/.openclaw/workspace
VAULT=/home/hanzhong/obsidian-orphancrawl/OrphanCrawl_openclaw
LOG="$WS/memory/concentration_refresh.log"
cd "$WS" || exit 1
{
  echo "--- $(date '+%F %T') SGT concentration refresh"
  python3 tail_study.py || { echo "FAIL tail_study"; exit 1; }
  python3 crowding_check.py || echo "WARN crowding_check degraded"
  python3 conviction_ledger.py alpha || { echo "FAIL alpha check"; exit 1; }
  python3 weight_velocity.py || echo "WARN weight_velocity degraded"
  python3 paper_pnl_dashboard.py || { echo "FAIL dashboard"; exit 1; }
  mkdir -p "$VAULT/Reports"
  cp "$WS/paper-pnl.html" "$VAULT/Reports/paper-pnl.html"
  cp "$VAULT/Reports/paper-pnl.html" "$WS/paper-pnl.html"
  bash scripts/serve_dashboard.sh >/dev/null 2>&1 || true
  bash scripts/publish_dashboard_repo.sh | tail -1
  echo "ok $(stat -c%s "$VAULT/Reports/paper-pnl.html") bytes"
} >> "$LOG" 2>&1
tail -3 "$LOG"
exit 0
