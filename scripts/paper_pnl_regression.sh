#!/usr/bin/env bash
# paper_pnl_regression.sh — one-command regression for the paper P&L dashboard.
# 2026-12-21: every check that was run piecemeal during the dashboard build,
# in the order that catches breakage early (compile -> pipeline -> render -> guards).
set -uo pipefail
WS=/home/hanzhong/.openclaw/workspace
VAULT=/home/hanzhong/obsidian-orphancrawl/OrphanCrawl_openclaw
URL=$(cat "$WS/memory/market/dashboard_url.txt" 2>/dev/null || true)
case "$URL" in *paper-pnl.html) ;; *) URL="$URL/paper-pnl.html" ;; esac
[ -z "${URL:-}" ] && URL=https://population-ranks-underwear-automobiles.trycloudflare.com/paper-pnl.html
cd "$WS" || exit 1
fail=0
step() { printf '\n[%s] %s\n' "$1" "$2"; }
ok()   { printf '  ok: %s\n' "$1"; }
bad()  { printf '  FAIL: %s\n' "$1"; fail=$((fail+1)); }

step 1 "py_compile generators"
python3 -m py_compile paper_pnl_dashboard.py dashboard_markets.py spy_options.py markets_data.py neutral_strategies.py desk_ls_paper.py theme_paper.py positions_news.py \
  && ok compile || bad compile

step 2 "paper pipeline (markets data -> news -> neutral -> desk -> dashboard)"
MD_PACE=2 timeout 240 python3 markets_data.py >/tmp/pp_reg_md.out 2>&1 && ok "markets $(tail -1 /tmp/pp_reg_md.out | cut -c1-90)" || bad "markets data (non-fatal: tab degrades)"
python3 positions_news.py >/tmp/pp_reg_news.out 2>&1 && ok "news $(tail -1 /tmp/pp_reg_news.out)" || bad news
python3 neutral_strategies.py >/tmp/pp_reg_neu.out 2>&1 && ok "neutral $(tail -1 /tmp/pp_reg_neu.out | cut -c1-80)" || bad neutral
python3 desk_ls_paper.py >/tmp/pp_reg_desk.out 2>&1 && ok "desk $(tail -1 /tmp/pp_reg_desk.out | cut -c1-80)" || bad desk
python3 tail_study.py >/tmp/pp_reg_tail.out 2>&1 && ok "tail $(tail -1 /tmp/pp_reg_tail.out | cut -c1-80)" || bad tail
python3 crowding_check.py >/tmp/pp_reg_crowd.out 2>&1 && ok "crowding $(tail -1 /tmp/pp_reg_crowd.out | cut -c1-80)" || bad crowding
python3 conviction_ledger.py alpha >/tmp/pp_reg_alpha.out 2>&1 && ok "alpha $(tail -1 /tmp/pp_reg_alpha.out | cut -c1-80)" || bad alpha
python3 paper_pnl_dashboard.py >/tmp/pp_reg_dash.out 2>&1 && ok "$(tail -1 /tmp/pp_reg_dash.out | cut -c1-90)" || bad dashboard
cp "$VAULT/Reports/paper-pnl.html" paper-pnl.html 2>/dev/null || true
if grep -q "SPY Option Chain" paper-pnl.html && grep -q "Expiry ladder" paper-pnl.html && grep -q "Max-pain pin" paper-pnl.html && python3 -c 'import json;d=json.load(open("memory/market/spy_options.json"));assert d.get("ok") and d.get("expiry_count",0)>5 and d.get("focus",{}).get("max_pain")'; then ok "options tab: max-pain + expiry ladder + chain present"; else bad "options tab content"; fi

step 2b "paper verdict script (approve/reject, offline copy)"
if python3 scripts/test_paper_verdict.py >/tmp/pp_reg_verdict.out 2>&1; then ok "$(tail -1 /tmp/pp_reg_verdict.out)"; else bad "test_paper_verdict"; tail -3 /tmp/pp_reg_verdict.out; fi

step 3 "headless render (Puppeteer .cjs from workspace node_modules)"
if [ -f scripts/verify_paper_pnl.cjs ]; then
  node scripts/verify_paper_pnl.cjs >/tmp/pp_reg_render.out 2>&1
  rc=$?
  cat /tmp/pp_reg_render.out | head -2
  grep -o '"failed":\[[^]]*\]' /tmp/pp_reg_render.out | head -1
  if [ $rc -eq 0 ] && grep -q '"overflow":0' /tmp/pp_reg_render.out && grep -q '"offsvgs":0' /tmp/pp_reg_render.out && grep -q '"failed":\[\]' /tmp/pp_reg_render.out; then ok render; else bad render; fi
else
  bad "scripts/verify_paper_pnl.cjs missing"
fi

step 4 "cron guard dry-run"
DRY_RUN=1 bash check_critical_crons.sh >/tmp/pp_reg_cron.out 2>&1 && ok "guard rc 0" || bad "cron guard rc $?"

step 4b "dashboard sync (book-job freshness hook)"
bash -n scripts/dashboard_sync.sh && ok "sync script syntax" || bad "dashboard_sync.sh syntax"
[ -f memory/.dashboard_sync_stamp ] && ok "baseline stamp present" || bad "dashboard sync stamp missing"
bash scripts/dashboard_sync.sh --dry-run >/tmp/pp_reg_sync.out 2>&1 && ok "dry-run rc 0 ($(head -1 /tmp/pp_reg_sync.out))" || bad "dashboard_sync.sh --dry-run rc $?"
grep -q 'dashboard_sync.sh' /home/hanzhong/.openclaw/workspace/memory/cron_guard_baseline.txt && grep -q '|dashboard-sync|' /home/hanzhong/.openclaw/workspace/memory/cron_guard_baseline.txt && ok "dashboard-sync in cron guard baseline" || bad "dashboard-sync missing from guard baseline"

step 5 "public URL"
code=$(curl -s -o /tmp/pp_reg_pub.html -w '%{http_code}' "$URL" || true)
[ "$code" = 200 ] && ok "$code $(wc -c < /tmp/pp_reg_pub.html) bytes" || bad "http $code"

echo
[ "$fail" -eq 0 ] && { echo "PAPER PNL REGRESSION: PASS"; exit 0; } || { echo "PAPER PNL REGRESSION: $fail FAILURE(S)"; exit 1; }
