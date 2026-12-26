#!/usr/bin/env bash
# Sync dashboard builders/data from the workspace into the LS_Fund_Dashboard repo and push.
set -u
W=/home/hanzhong/.openclaw/workspace
D=/home/hanzhong/LS_Fund_Dashboard
git -C "$D" pull -q --ff-only 2>/dev/null || true
mkdir -p "$D/memory/crypto" "$D/memory/outlook_2027"
cd "$W" || exit 1
for f in paper_pnl_dashboard.py dashboard_markets.py spy_options.py markets_data.py positions_news.py \
         neutral_strategies.py desk_ls_paper.py desk_anchors.py theme_paper.py \
         bl_sector_paper.py bl_sector_rotation.py funding_carry.py outlook_2027.py \
         weight_velocity.py weight_velocity_card.py; do
  [ -f "$f" ] && cp "$f" "$D/$f"
done
cp scripts/serve_dashboard.sh scripts/paper_pnl_regression.sh scripts/verify_paper_pnl.cjs scripts/paper_pnl_cron.js scripts/paper_data_cron.js scripts/outlook_eq_cron.js scripts/outlook_cr_cron.js scripts/paper_build_cron.js scripts/outlook_eq_worker.sh scripts/outlook_cr_worker.sh scripts/paper_build_wait.sh "$D/scripts/" 2>/dev/null
cp memory/market/markets_data.json memory/market/paper_benchmarks.json memory/market/paper_sentiment.json memory/market/spy_options.json "$D/memory/market/" 2>/dev/null
cp memory/desk_ls/paper.json "$D/memory/desk_ls/" 2>/dev/null
cp memory/neutral/paper.json memory/neutral/backtest.json memory/neutral/prices.json "$D/memory/neutral/" 2>/dev/null
cp memory/theme_paper/config.json "$D/memory/theme_paper/" 2>/dev/null
cp memory/theme_paper/ledger.jsonl "$D/memory/theme_paper/" 2>/dev/null
cp memory/desk_anchors/backtest.json memory/desk_anchors/config.json memory/desk_anchors/prices.json "$D/memory/desk_anchors/" 2>/dev/null
cp memory/news/positions_news.json "$D/memory/news/" 2>/dev/null
cp memory/crypto/funding_carry.json "$D/memory/crypto/" 2>/dev/null
mkdir -p "$D/memory/weight_velocity"
cp memory/weight_velocity/state.json "$D/memory/weight_velocity/" 2>/dev/null
cp memory/outlook_2027/*.json "$D/memory/outlook_2027/" 2>/dev/null
cp "Memory/CryptoTrade/portfolio_state.json" "$D/Memory/CryptoTrade/" 2>/dev/null
cp strategies/meteora-dlmm/pnl_state.json "$D/strategies/meteora-dlmm/" 2>/dev/null
cp /home/hanzhong/spy0dte/cache/paper.json "$D/spy0dte_cache/paper.json" 2>/dev/null
cp paper-pnl.html "$D/paper-pnl.html" 2>/dev/null
cd "$D" || exit 1
if ! git status --porcelain | grep -q .; then echo "dashboard repo: nothing to push"; exit 0; fi
git add -A
git -c user.name=OrphanCrawl -c user.email=orphancrawl@local commit -q -m "daily dashboard data refresh $(date +%F)" || exit 1
timeout 60 git push -q origin main 2>&1 | tail -2 || { echo "dashboard repo: push failed"; exit 1; }
echo "dashboard repo: pushed $(git log --oneline -1)"
