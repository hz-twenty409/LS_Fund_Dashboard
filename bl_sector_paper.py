#!/usr/bin/env python3
"""BL-lite sector rotation — monthly paper book with a month-by-month ledger.

Hz approved this as a monthly allocation overlay, paper only, 12 rebalances
before any verdict. This script is the book:

  --replay       rebuild the monthly ledger from history (shows PnL progress now)
  --month-end    one live paper step: mark the open position, close it, open the
                 next one at today's weights (run on the last trading day)
  --status       show current open position and cumulative PnL

Ledger: memory/quant/bl_sector_paper.jsonl (append-only, one row per rebalance).
Universe: the classic 9 SPDR sectors, so the history reaches 2010.
Rule on record: BL-lite, equal-weight prior, 12-1 momentum views, 25% cap,
long-only, 5bp per unit of turnover. Kill criterion (pre-registered): if the book
trails equal-weight sectors after costs over the 12 paper rebalances, it dies.

Usage: bl_sector_paper.py --replay | --month-end | --status
"""
import json
import os
import sys
import datetime as dt

import numpy as np
import pandas as pd

sys.path.insert(0, "/home/hanzhong/.openclaw/workspace")
import bl_sector_rotation as base

SECTORS = ["XLK", "XLF", "XLV", "XLY", "XLP", "XLE", "XLI", "XLB", "XLU"]
CAP = 0.25
COST_BP = 5.0
LEDGER = "/home/hanzhong/.openclaw/workspace/memory/quant/bl_sector_paper.jsonl"
START = "2010-01-01"


def load(years=17):
    cols = {s: base.series(s, rng="20y") for s in SECTORS + ["SPY"]}
    df = pd.DataFrame(cols).dropna()
    df = df[df.index >= pd.Timestamp(START)]
    return df


def weights_for(mode, hist):
    """Sectors only. SPY is the benchmark, never a holding: a book that can
    hold SPY is not a sector rotation and cannot be compared to one."""
    if mode == "spy":
        w = {c: 0.0 for c in hist.columns}
        w["SPY"] = 1.0
        return pd.Series(w)[hist.columns]
    if mode == "equal":
        w = {c: (1.0 / len(SECTORS) if c in SECTORS else 0.0) for c in hist.columns}
        return pd.Series(w)[hist.columns]
    if mode == "bl":
        b = base.bl_weights(hist[SECTORS], cap=CAP)
        w = {c: (float(b.get(c, 0.0)) if c in SECTORS else 0.0) for c in hist.columns}
        return pd.Series(w)[hist.columns]
    raise ValueError(mode)


def replay(prices, mode):
    mends = base.month_ends(prices.index)
    rets = prices.pct_change().fillna(0.0)
    w_prev = weights_for("equal", prices.iloc[:300])
    eq, rows = 1.0, []
    for i, d in enumerate(mends[:-1]):
        nxt = mends[i + 1]
        hist = prices[prices.index <= d]
        if len(hist) < 300:
            continue
        w = weights_for(mode, hist)
        turn = float((w - w_prev).abs().sum())
        cost = turn * COST_BP / 10000.0
        seg = rets[(rets.index > d) & (rets.index <= nxt)]
        gross = 1.0
        for _, row in seg.iterrows():
            gross *= (1.0 + float(np.dot(w.values, row[prices.columns].values)))
        ret = (1.0 - cost) * gross - 1.0
        eq *= (1.0 + ret)
        rows.append({"month": str(pd.Timestamp(nxt).date()), "mode": mode,
                     "ret_pct": round(ret * 100, 3), "equity": round(eq, 4),
                     "turnover": round(turn, 3),
                     "weights": {k: round(float(v), 4) for k, v in w.items() if abs(v) > 0.001}})
        w_prev = w
    return rows


def stat_block(rows):
    if not rows:
        return {}
    eq = pd.Series([1.0] + [r["equity"] for r in rows],
                   index=[pd.Timestamp(rows[0]["month"]) - pd.Timedelta(days=1)]
                         + [pd.Timestamp(r["month"]) for r in rows])
    r = eq.pct_change().dropna()
    yrs = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(12)
    dd = float((eq / eq.cummax() - 1).min())
    return {"total_pct": round((eq.iloc[-1] / eq.iloc[0] - 1) * 100, 1),
            "cagr_pct": round(cagr * 100, 2),
            "vol_pct": round(vol * 100, 2),
            "sharpe": round(float(r.mean() / r.std() * np.sqrt(12)), 2) if r.std() else 0.0,
            "maxdd_pct": round(dd * 100, 2),
            "months": len(rows),
            "last_month_pct": rows[-1]["ret_pct"],
            "best_month_pct": round(max(x["ret_pct"] for x in rows), 2),
            "worst_month_pct": round(min(x["ret_pct"] for x in rows), 2),
            "win_pct": round(100.0 * sum(1 for x in rows if x["ret_pct"] > 0) / len(rows), 1)}


def cmd_replay():
    prices = load()
    out = {}
    led = []
    for mode in ("spy", "equal", "bl"):
        rows = replay(prices, mode)
        out[mode] = stat_block(rows)
        if mode == "bl":
            led = rows
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    with open(LEDGER, "w") as fh:
        for r in led:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    print("window %s -> %s · 9 sectors · 5bp · cap 25%%"
          % (led[0]["month"], led[-1]["month"]))
    print("  %-6s %9s %8s %7s %8s %9s %6s"
          % ("mode", "total%", "CAGR%", "vol%", "Sharpe", "maxDD%", "win%"))
    for m, s in out.items():
        print("  %-6s %9.1f %8.2f %7.2f %8.2f %9.2f %6.1f"
              % (m, s["total_pct"], s["cagr_pct"], s["vol_pct"], s["sharpe"],
                 s["maxdd_pct"], s["win_pct"]))
    print("\n  last 12 months (BL-lite):")
    for r in led[-12:]:
        top = sorted(r["weights"].items(), key=lambda kv: -kv[1])[:3]
        print("  %s  %+6.2f%%  eq %.3f  top %s"
              % (r["month"], r["ret_pct"], r["equity"],
                 " ".join("%s %.0f%%" % (k, v * 100) for k, v in top)))
    print("\n  ledger -> %s (%d rows)" % (LEDGER, len(led)))
    return 0


def cmd_status():
    if not os.path.exists(LEDGER):
        print("no ledger yet — run --replay")
        return 1
    rows = [json.loads(l) for l in open(LEDGER) if l.strip()]
    last = rows[-1]
    print("last rebalance %s  ret %+.2f%%  equity %.3f"
          % (last["month"], last["ret_pct"], last["equity"]))
    print("  weights: " + " ".join("%s %.1f%%" % (k, v * 100)
                                   for k, v in sorted(last["weights"].items(), key=lambda kv: -kv[1])))
    print("  cumulative %+.1f%% over %d months" % ((last["equity"] - 1) * 100, len(rows)))
    return 0


def _last_bday(day):
    d = day
    while True:
        nxt = d + dt.timedelta(days=1)
        if nxt.month != d.month and nxt.weekday() < 5:
            return d
        if nxt.month != d.month and nxt.weekday() >= 5:
            # month ends on a weekend: last weekday of this month is the trigger
            return d
        d = nxt


def cmd_month_end(force=False, dry=False):
    """Mark the open paper row, then open the next one at today's weights."""
    today = dt.date.today()
    if not force and _last_bday(today) != today:
        return 0
    prices = load()
    w_new = weights_for("bl", prices)
    rows = [json.loads(l) for l in open(LEDGER)] if os.path.exists(LEDGER) else []
    open_row = None
    for r in rows:
        if r.get("open") and not r.get("closed"):
            open_row = r
    if open_row:
        start = pd.Timestamp(open_row["month"])
        seg = prices[(prices.index > start)]
        cur = float(np.dot([open_row["weights"].get(c, 0.0) for c in prices.columns],
                           prices.iloc[-1].values / prices.loc[seg.index[0]].values - 1.0))             if len(seg) else 0.0
        # chain daily returns properly
        rets = prices.pct_change().dropna()
        rets = rets[rets.index > start]
        growth = 1.0
        wv = np.array([open_row["weights"].get(c, 0.0) for c in prices.columns])
        for _, row in rets.iterrows():
            growth *= (1.0 + float(np.dot(wv, row.values)))
        ret = growth - 1.0
        turn = float(sum(abs(w_new.get(c, 0.0) - open_row["weights"].get(c, 0.0))
                         for c in prices.columns))
        cost = turn * COST_BP / 10000.0
        ret_net = (1.0 + ret) * (1.0 - cost) - 1.0
        open_row["closed"] = True
        open_row["ret_pct"] = round(ret_net * 100, 3)
        open_row["equity"] = round(float(open_row.get("equity_prev", 1.0)) * (1.0 + ret_net), 4)
        open_row["turnover"] = round(turn, 3)
        eq_prev = open_row["equity"]
        print("marked %s  ret %+.2f%%  equity %.3f" % (open_row["month"], ret_net * 100, eq_prev))
    else:
        eq_prev = 1.0
    row = {"month": str(today), "mode": "bl", "ret_pct": None, "equity": None,
           "equity_prev": eq_prev, "turnover": None, "open": True,
           "weights": {k: round(float(v), 4) for k, v in w_new.items() if abs(v) > 0.001}}
    rows.append(row)
    print("opened %s  %s" % (today, " ".join("%s %.0f%%" % (k, v * 100)
                                             for k, v in sorted(row["weights"].items(), key=lambda kv: -kv[1]))))
    if dry:
        print("(dry run — nothing written)")
        return 0
    with open(LEDGER, "w") as fh:
        for r in rows:
            fh.write(json.dumps(r, sort_keys=True) + chr(10))
    return 0


if __name__ == "__main__":
    if "--replay" in sys.argv:
        sys.exit(cmd_replay())
    if "--month-end" in sys.argv:
        sys.exit(cmd_month_end(force="--force" in sys.argv, dry="--dry-run" in sys.argv))
    if "--status" in sys.argv:
        sys.exit(cmd_status())
    print(__doc__)
    sys.exit(2)
