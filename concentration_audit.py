#!/usr/bin/env python3
"""concentration_audit.py — effective-N, SPY beta and cost drag for the neutral sleeves.

Motivation (Hz 2026-12-25): "narrow the basket, concentrate and go long?" — the
question only has an empirical answer if we measure concentration (effective N),
residual market exposure (beta to SPY) and the cost haircut we are currently
ignoring (all neutral sleeves are gross of costs and borrow).

Output: memory/neutral/concentration.json  (read by paper_pnl_dashboard.py)

Assumptions (explicit, deterministic):
  * effective N = 1 / sum(w^2) over the *names* held, equal-weighted.
  * one-way trading cost 5 bp for US large-cap equities, 10 bp for crypto.
  * annual gross turnover T (units of sleeve capital):
      - sleeves with a trade count: T = trades / years * 2 (open + close of 2 legs)
      - factor baskets: reported as an assumed T = 15 (monthly-ish rebalance),
        labelled 'assumed'.
  * cost drag = T * one-way cost.  Net CAGR = CAGR - drag (simple subtraction,
    a first-order haircut only — deliberately conservative and easy to audit).
"""
import json, pathlib, statistics, datetime

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
NEU = WS / "memory/neutral"
BT = NEU / "backtest.json"
PRICES = NEU / "prices.json"
OUT = NEU / "concentration.json"

COST_BPS = 5.0        # one-way, US large caps
COST_BPS_CRYPTO = 10.0
ASSUMED_T = 15.0      # units/yr for factor baskets that do not log trades
KILL_NET_SHARPE = 0.5  # pre-registered kill rule: 6-month net Sharpe below this -> review/kill

HOLDINGS = {
    # sleeve key -> (names held, note)
    "s1_carry":          (1,  "BTC spot long + BTC perp short (1 asset, 2 legs)"),
    "s1_carry_eth":      (1,  "ETH spot long + ETH perp short (1 asset, 2 legs)"),
    "s3_quality_neutral":(7,  "long V/MA/COST/MSFT vs M/KSS/BBWI, SPY-beta hedged"),
    "s4_smh_qqq":        (2,  "long SMH, short beta x QQQ"),
    "s5_lowvol_mom":     (20, "10 long / 10 short from a 49-name universe, 21d rebalance"),
    "crypto_pair_eth_btc":(2, "long ETH / short BTC z-score pair"),
}

def daily(block):
    d = (block or {}).get("daily") or []
    return [(str(x[0])[:10], float(x[1])) for x in d if x and x[1] is not None]

def rets(series):
    out = {}
    for i in range(1, len(series)):
        d0, _ = series[i-1]; d1, v1 = series[i]
        v0 = series[i-1][1]
        if v0:
            out[d1] = v1 / v0 - 1.0
    return out

def beta_to_spy(sr, spy_r):
    """Return (beta, t-stat of beta) vs SPY daily returns, or (None, None)."""
    common = sorted(set(sr) & set(spy_r))
    if len(common) < 30:
        return None, None
    xs = [spy_r[d] for d in common]; ys = [sr[d] for d in common]
    n = len(xs)
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None, None
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    beta = cov / sxx
    if n > 2:
        alpha = my - beta * mx
        sse = sum((y - (alpha + beta * x)) ** 2 for x, y in zip(xs, ys))
        se = (sse / (n - 2) / sxx) ** 0.5
        t = (beta / se) if se > 0 else None
    else:
        t = None
    return beta, t

def trailing_net_sharpe(daily_series, drag_pct, months=6):
    """Net Sharpe over the last N months, using the daily series and the annual drag."""
    pts = [(d, v) for d, v in daily_series if v]
    if len(pts) < 40:
        return None
    try:
        end = datetime.date.fromisoformat(pts[-1][0][:10])
        cut = end - datetime.timedelta(days=int(months * 30.44))
        seg = [(d, v) for d, v in pts if datetime.date.fromisoformat(d[:10]) >= cut]
    except Exception:
        seg = pts[-126:]
    if len(seg) < 30:
        return None
    rs = [seg[i][1] / seg[i - 1][1] - 1 for i in range(1, len(seg))]
    try:
        d0 = datetime.date.fromisoformat(seg[0][0][:10]); d1 = datetime.date.fromisoformat(seg[-1][0][:10])
        yrs_seg = max((d1 - d0).days / 365.25, 1e-9)
    except Exception:
        yrs_seg = len(seg) / 252.0
    ppy = min(max(len(rs) / yrs_seg, 1.0), 400.0)
    mean = statistics.fmean(rs)
    var = sum((r - mean) ** 2 for r in rs) / max(len(rs) - 1, 1)
    vol = (var ** 0.5) * (ppy ** 0.5)
    if vol <= 0:
        return None
    cost_per = (drag_pct or 0.0) / 100.0 / ppy
    return round((mean - cost_per) * ppy / vol, 2)

def main():
    d = json.loads(BT.read_text())
    p = json.loads(PRICES.read_text())
    spy_rows = [(str(r[0])[:10], float(r[1])) for r in (p.get("SPY", {}).get("rows") or [])]
    spy_r = rets(spy_rows)

    rows = []
    blocks = []
    for k, v in d.items():
        if k == "generated":
            continue
        if isinstance(v, dict) and "cagr" in v:
            blocks.append((k, v))
        elif isinstance(v, dict):
            for k2, v2 in v.items():
                if isinstance(v2, dict) and "cagr" in v2 and k2 != "spy":
                    blocks.append((k + "/" + k2, v2))

    for name, st in blocks:
        if name.startswith("regime") or name.startswith("crypto_regime"):
            continue  # overlays on 60/40, not sleeves — no holdings, no effective N
        series = daily(st)
        b, bt = beta_to_spy(rets(series), spy_r) if series else (None, None)
        base = {"sleeve": name, "cagr": st.get("cagr"), "vol": st.get("vol"),
                "sharpe": st.get("sharpe"), "mdd": st.get("mdd"),
                "days": st.get("days"), "trades": st.get("trades"),
                "beta_spy": round(b, 3) if b is not None else None,
                "beta_t": round(bt, 2) if bt is not None else None,
                "start": st.get("start"), "end": st.get("end")}
        if name in HOLDINGS:
            n_names, note = HOLDINGS[name]
            base["names"] = n_names
            base["eff_n"] = round(1.0 / (n_names * (1.0 / n_names) ** 2), 1) if n_names else None
            base["holdings_note"] = note
        else:
            base["names"] = 2 if "/" in name else None
            base["eff_n"] = 2.0 if "/" in name else None
        # turnover / cost drag
        crypto = name.startswith("s1") or name.startswith("crypto")
        oneway = COST_BPS_CRYPTO if crypto else COST_BPS
        yrs = None
        try:
            _d0 = datetime.date.fromisoformat(str(st.get("start"))[:10])
            _d1 = datetime.date.fromisoformat(str(st.get("end"))[:10])
            yrs = max((_d1 - _d0).days / 365.25, 0.25)
        except Exception:
            yrs = max((st.get("days") or 0) / 252.0, 0.25)
        if st.get("trades"):
            T = st["trades"] / yrs * 2.0
            base["turnover_source"] = "trades"
        elif base.get("eff_n"):
            T = ASSUMED_T
            base["turnover_source"] = "assumed"
        else:
            T = None
        if T:
            drag = T * oneway / 100.0   # percent of capital per year
            base["turnover_yr"] = round(T, 1)
            base["cost_drag_pct"] = round(drag, 2)
            if base.get("cagr") is not None:
                base["net_cagr"] = round(base["cagr"] - drag, 2)
                if base.get("vol"):
                    base["net_sharpe"] = round((base["cagr"] - drag) / base["vol"], 2)
            n6 = trailing_net_sharpe(series, drag) if series else None
            base["net_sharpe_6m"] = n6
            base["kill_rule"] = ("KILL" if (n6 is not None and n6 < KILL_NET_SHARPE) else ("OK" if n6 is not None else "—"))
        rows.append(base)

    rows.sort(key=lambda r: (r.get("eff_n") is None, r.get("eff_n") or 0))
    out = {"generated": datetime.date.today().isoformat(),
           "assumptions": {"oneway_bps_equity": COST_BPS, "oneway_bps_crypto": COST_BPS_CRYPTO,
                           "assumed_turnover_factor_baskets": ASSUMED_T},
           "rows": rows}
    OUT.write_text(json.dumps(out, indent=1))
    for r in rows:
        print(f"{r['sleeve']:22s} N={str(r.get('eff_n')):5s} beta={str(r.get('beta_spy')):6s} "
              f"cagr={r.get('cagr')} drag={r.get('cost_drag_pct')} net={r.get('net_cagr')}")
    print("wrote", OUT)

if __name__ == "__main__":
    main()
