# LS Fund Dashboard

Read-only paper-trading dashboard for the LS Fund books: three tabs (Equity / Crypto / Markets & Macro), rendered as a single static HTML page by Python.

## Layout
- `paper_pnl_dashboard.py` — builds the page (tabs, cards, charts) from the JSON state files in `memory/`
- `dashboard_markets.py` — Markets & Macro tab renderers (sectors, themes, seasonality, credit, bonds)
- `markets_data.py` — daily fetcher (Yahoo closes, Treasury curve, CoinGecko) -> `memory/market/markets_data.json`
- `concentration_audit.py` — effective N, SPY beta, turnover cost drag for the neutral sleeves -> `memory/neutral/concentration.json` (audit card on the dashboard)
- `positions_news.py` / `neutral_strategies.py` / `desk_ls_paper.py` / `desk_anchors.py` / `theme_paper.py` — book marks and news
- `memory/` — paper book state (paper.json, ledger.jsonl, backtests, sentiment, markets data)
- `strategies/meteora-dlmm/pnl_state.json`, `spy0dte_cache/paper.json` — LP + 0DTE paper state snapshots
- `scripts/` — nightly cron wrapper, static server + tunnel, headless regression check
- `paper-pnl.html` — last rendered page

## Run
```bash
python3 markets_data.py           # refresh market data (rate-limited, ~30s)
python3 positions_news.py && python3 neutral_strategies.py && python3 desk_ls_paper.py
python3 theme_paper.py            # daily mark for the theme book
python3 paper_pnl_dashboard.py    # writes Reports/paper-pnl.html
bash scripts/serve_dashboard.sh   # local http.server :8899 + cloudflared quick tunnel
bash scripts/paper_pnl_regression.sh   # headless checks
```

Notes: paths assume the OpenClaw workspace layout (`~/.openclaw/workspace`); the 0DTE paper state is read from `~/spy0dte/cache/paper.json`. Paper only — no orders, no live capital. Backtests are gross of costs and borrow.
