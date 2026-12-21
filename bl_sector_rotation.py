#!/usr/bin/env python3
"""Black-Litterman-lite sector rotation vs its own controls — paper backtest.

Third and last portable idea from the bot board (bots 2 and 9). The full
BL test on SPY/IEF/GLD was rejected (bl_rebalance_study.py): the model added
nothing over its prior. This is the version that could actually differ — 11
US sector ETFs, where the views (sector momentum) have somewhere to go.

Modes
  bl     - equal-weight prior, 12-1 momentum views, long-only MV, 30% cap
  mom4   - control: equal weight the top 4 sectors by 12-1 momentum
  equal  - control: equal weight all 11 sectors
  spy    - control: SPY only
Monthly rebalance, 10bp per unit of turnover, adjusted closes.

Grader, fixed BEFORE the run (all must pass)
  BL Sharpe >= 0.50 · BL Sharpe >= equal-weight sector Sharpe + 0.10 ·
  BL maxDD >= -25% · BL CAGR >= equal-weight sector CAGR · >= 60 months

Usage: bl_sector_rotation.py [--json] [--years N]
"""
import json
import sys
import urllib.request
import datetime as dt

import numpy as np
import pandas as pd

SECTORS = ["XLK", "XLF", "XLV", "XLY", "XLP", "XLE", "XLI", "XLB", "XLRE", "XLU", "XLC"]
UA = {"User-Agent": "Mozilla/5.0 (research)"}
TAU = 0.05
DELTA = 2.5
CAP = 0.30
COST_BP = 10.0
GRADER = {"sharpe_min": 0.50, "sharpe_edge": 0.10,
          "maxdd_max": -25.0, "months_min": 60}


def series(sym, rng="12y"):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s"
           "?range=%s&interval=1d" % (sym, rng))
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as fh:
        js = json.loads(fh.read().decode())
    res = js["chart"]["result"][0]
    ts = res["timestamp"]
    ind = res["indicators"]
    px = None
    if "adjclose" in ind:
        px = ind["adjclose"][0].get("adjclose")
    if not px:
        px = ind["quote"][0]["close"]
    idx = [dt.datetime.fromtimestamp(t, dt.UTC).date() for t in ts]
    return pd.Series(px, index=pd.to_datetime(idx), name=sym).dropna()


def load(years):
    cols = {s: series(s) for s in SECTORS + ["SPY"]}
    df = pd.DataFrame(cols).dropna()
    return df[df.index >= df.index.max() - pd.DateOffset(years=years)]


def month_ends(idx):
    s = pd.Series(idx, index=idx)
    return list(s.groupby([idx.year, idx.month]).last().values)


def bl_weights(hist, cap=CAP):
    rets = hist.pct_change().dropna()
    n = hist.shape[1]
    if len(rets) < 120:
        return pd.Series(np.repeat(1.0 / n, n), index=hist.columns)
    prior = pd.Series(np.repeat(1.0 / n, n), index=hist.columns)
    sigma = rets.cov().values * 252
    pi = DELTA * sigma.dot(prior.values)
    P = np.eye(n)
    Q = np.zeros(n)
    omega = np.zeros((n, n))
    for i, s in enumerate(hist.columns):
        px = hist[s]
        mom = (px.iloc[-22] / px.iloc[-253] - 1.0) if len(px) > 253 else 0.0
        Q[i] = float(np.clip(mom, -0.20, 0.40))
        vol = rets[s].std() * np.sqrt(252)
        omega[i, i] = max(0.05 ** 2 + (vol ** 2) * 0.10, 1e-6)
    try:
        tau_s = TAU * sigma
        A = np.linalg.inv(tau_s) + P.T.dot(np.linalg.inv(omega)).dot(P)
        mu = np.linalg.inv(A).dot(np.linalg.inv(tau_s).dot(pi)
                                  + P.T.dot(np.linalg.inv(omega)).dot(Q))
        raw = np.linalg.inv(sigma).dot(mu)
    except np.linalg.LinAlgError:
        return prior
    w = np.clip(raw, 0.0, None)
    if w.sum() <= 0:
        return prior
    w = w / w.sum()
    for _ in range(20):
        over = w > cap
        if not over.any():
            break
        w = np.where(over, cap, w)
        room = ~over
        tot = w[room].sum()
        if tot <= 0:
            break
        w[room] = (1.0 - cap * over.sum()) * w[room] / tot
    return pd.Series(w, index=hist.columns)


def weights_for(mode, hist):
    n = hist.shape[1]
    if mode == "equal":
        return pd.Series(np.repeat(1.0 / n, n), index=hist.columns)
    if mode == "spy":
        return pd.Series([1.0 if s == "SPY" else 0.0 for s in hist.columns], index=hist.columns)
    if mode == "bl":
        return bl_weights(hist)
    if mode == "mom4":
        mom = {}
        for s in hist.columns:
            if s == "SPY":
                continue
            px = hist[s]
            mom[s] = (px.iloc[-22] / px.iloc[-253] - 1.0) if len(px) > 253 else 0.0
        top = sorted(mom, key=mom.get, reverse=True)[:4]
        w = {s: (0.25 if s in top else 0.0) for s in hist.columns}
        return pd.Series(w)
    raise ValueError(mode)


def run(prices, mode):
    mends = month_ends(prices.index)
    rets = prices.pct_change().fillna(0.0)
    w_prev = weights_for("equal", prices.iloc[:300])
    eq, curve, turn_total = 1.0, [], 0.0
    for i, d in enumerate(mends[:-1]):
        if i < 13:
            continue
        nxt = mends[i + 1]
        hist = prices[prices.index <= d]
        w = weights_for(mode, hist)
        turn = float((w - w_prev).abs().sum())
        turn_total += turn
        eq *= (1.0 - turn * COST_BP / 10000.0)
        seg = rets[(rets.index > d) & (rets.index <= nxt)]
        for _, row in seg.iterrows():
            eq *= (1.0 + float(np.dot(w.values, row[prices.columns].values)))
            curve.append((row.name, eq))
        w_prev = w
    return pd.Series(dict(curve)), turn_total


def stats(curve, months):
    r = curve.pct_change().dropna()
    yrs = max((curve.index[-1] - curve.index[0]).days / 365.25, 1e-9)
    cagr = (curve.iloc[-1] / curve.iloc[0]) ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(252)
    dd = float((curve / curve.cummax() - 1).min())
    return {"cagr": round(cagr * 100, 2), "vol": round(vol * 100, 2),
            "sharpe": round(float(r.mean() * 252 / vol), 2) if vol else 0.0,
            "maxdd": round(dd * 100, 2), "months": months}


def main(argv):
    years = 9
    if "--years" in argv:
        years = int(argv[argv.index("--years") + 1])
    prices = load(years)
    mends = month_ends(prices.index)
    res = {}
    for mode in ("spy", "equal", "mom4", "bl"):
        curve, turn = run(prices, mode)
        if curve.empty:
            res[mode] = {"error": "empty curve"}
            continue
        st = stats(curve, len(mends))
        st["turnover_per_year"] = round(turn / max(years, 1), 2)
        res[mode] = st
    out = {"window": [str(prices.index[0].date()), str(prices.index[-1].date())],
           "grader": GRADER, "results": res}
    if "--json" in argv:
        print(json.dumps(out, indent=2))
        return 0
    print("window %s -> %s · %d sectors + SPY" % (tuple(out["window"] + [len(SECTORS)])))
    print("  %-7s %7s %7s %8s %8s %9s" % ("mode", "CAGR%", "vol%", "Sharpe", "maxDD%", "turn/yr"))
    for m, s in res.items():
        if "error" in s:
            print("  %-7s %s" % (m, s["error"])); continue
        print("  %-7s %7.2f %7.2f %8.2f %8.2f %9.2f"
              % (m, s["cagr"], s["vol"], s["sharpe"], s["maxdd"], s["turnover_per_year"]))
    bl, eqm = res.get("bl"), res.get("equal")
    fails = []
    if not bl or "error" in bl:
        fails.append("BL produced no curve")
    else:
        if bl["sharpe"] < GRADER["sharpe_min"]:
            fails.append("BL Sharpe %.2f < %.2f" % (bl["sharpe"], GRADER["sharpe_min"]))
        if eqm and bl["sharpe"] < eqm["sharpe"] + GRADER["sharpe_edge"]:
            fails.append("BL Sharpe %.2f not >= equal %.2f + %.2f"
                         % (bl["sharpe"], eqm["sharpe"], GRADER["sharpe_edge"]))
        if bl["maxdd"] < GRADER["maxdd_max"]:
            fails.append("BL maxDD %.1f%% worse than %.0f%%" % (bl["maxdd"], GRADER["maxdd_max"]))
        if eqm and bl["cagr"] < eqm["cagr"]:
            fails.append("BL CAGR %.2f%% < equal %.2f%%" % (bl["cagr"], eqm["cagr"]))
        if bl["months"] < GRADER["months_min"]:
            fails.append("only %d months" % bl["months"])
    print("  GRADE: %s" % ("PASS" if not fails else "REJECT"))
    for f in fails:
        print("    - " + f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
