#!/usr/bin/env python3
"""outlook_2027.py - backtest + paper books for the 2027 outlook sleeves.

Equity: EQ1 A1 130/30 AI make-or-break, EQ2 dispersion vol-cap (proxy, vol-point P&L),
        EQ3 rates & credit carry (TLT/SHV, price-only).
Crypto: CR1 tokenization LINK/ONDO long vs BTC short, CR2 funding-spike harvest (BTC/ETH),
        CR3 regime-scaled crypto beta (BTC/ETH).

Read-only: writes memory/outlook_2027/{backtest.json,paper.json,crypto_prices.json}.
Caveats are recorded per sleeve: gross of costs/borrow, daily-rebalanced weights,
no options/IV data (EQ2 proxy), coupons/credit spreads excluded (EQ3), basis ignored (CR2).
"""
import json, math, pathlib, statistics, time, urllib.request
from datetime import datetime

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
DIR = WS / "memory" / "outlook_2027"
DIR.mkdir(parents=True, exist_ok=True)
TODAY = datetime.now().strftime("%Y-%m-%d")

def load(p, d=None):
    try:
        return json.loads(pathlib.Path(p).read_text())
    except Exception:
        return d

def post(payload, timeout=25):
    req = urllib.request.Request("https://api.hyperliquid.xyz/info", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def crypto_prices():
    """Daily closes for LINK, ONDO, BTC from Hyperliquid candles (cached per day)."""
    cache = load(DIR / "crypto_prices.json", {}) or {}
    if cache.get("date") == TODAY and all(cache.get(k) for k in ("LINK", "ONDO", "BTC", "ETH")):
        return cache
    out = {"date": TODAY}
    now = int(time.time() * 1000)
    for sym in ("LINK", "ONDO", "BTC", "ETH"):
        rows = []
        try:
            c = post({"type": "candleSnapshot", "req": {"coin": sym, "interval": "1d",
                      "startTime": now - 400 * 86400000, "endTime": now}})
            for x in c:
                d = datetime.fromtimestamp(x["t"] / 1000, __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
                rows.append([d, float(x["c"])])
        except Exception as e:
            rows = (cache.get(sym) or [])
        out[sym] = rows
    (DIR / "crypto_prices.json").write_text(json.dumps(out))
    return out

def series(stats_ret):
    """[[date, ret]] -> [[date, idx=100]]"""
    idx, out = 100.0, []
    for d, r in stats_ret:
        idx *= (1 + r)
        out.append([d, idx])
    return out

def st(daily):
    rets = [daily[i][1] / daily[i - 1][1] - 1 for i in range(1, len(daily))]
    if not rets:
        return {"total_pct": 0, "vol_pct": 0, "max_dd_pct": 0, "sharpe": 0, "days": 0}
    peak, dd = daily[0][1], 0
    for d, v in daily:
        peak = max(peak, v); dd = min(dd, v / peak - 1)
    mu = statistics.fmean(rets); sd = statistics.pstdev(rets) or 1e-12
    return {"total_pct": round((daily[-1][1] / daily[0][1] - 1) * 100, 2),
            "vol_pct": round(sd * math.sqrt(252) * 100, 2),
            "max_dd_pct": round(dd * 100, 2),
            "sharpe": round(mu / sd * math.sqrt(252), 2),
            "days": len(daily)}

# ---------- equity ----------
def eq1(px):
    longs = {"NVDA": .325, "TSM": .325, "AVGO": .325, "ASML": .325}
    shorts = {"CRWV": .09, "BRUN": .09, "NBIS": .06, "APLD": .06}
    dates = sorted(set(px["NVDA"]["rows"][i][0] for i in range(len(px["NVDA"]["rows"]))))
    closes = {s: {r[0]: r[1] for r in px[s]["rows"]} for s in list(longs) + list(shorts) if s in px}
    out, prev = [], None
    for d in dates:
        if any(d not in closes.get(s, {}) for s in list(longs) + list(shorts)):
            prev = None; continue
        if prev is None:
            prev = d; continue
        rl = sum(w * (closes[s][d] / closes[s][prev] - 1) for s, w in longs.items())
        rs = sum(w * (closes[s][d] / closes[s][prev] - 1) for s, w in shorts.items())
        out.append([d, rl - rs]); prev = d
    return out

AI8 = ["NVDA", "AMD", "AVGO", "TSM", "MU", "MSFT", "GOOGL", "AMZN"]


def rv(arr):
    return statistics.pstdev(arr) * math.sqrt(252) * 100


def eq2(px):
    """Dispersion proxy: mean 21d realised vol of 8 AI names minus QQQ 21d vol.
    Long the spread when it sits below its own 40th percentile (cheap), flat above 60th.
    P&L in vol points at 1% of NAV per vol point on a 10k sleeve."""
    cl = {s: {r[0]: r[1] for r in px[s]["rows"]} for s in AI8 if s in px}
    q = {r[0]: r[1] for r in px["QQQ"]["rows"]}
    dates = sorted(set(q) & set.intersection(*[set(cl[s]) for s in cl]))
    out, spreads, on = [], [], False
    for i in range(22, len(dates)):
        d = dates[i]
        sv = []
        for s in cl:
            arr = [cl[s][dates[i - k]] / cl[s][dates[i - k - 1]] - 1 for k in range(21)]
            sv.append(rv(arr))
        qarr = [q[dates[i - k]] / q[dates[i - k - 1]] - 1 for k in range(21)]
        sp = statistics.fmean(sv) - rv(qarr)
        hist = spreads[-120:]
        if len(hist) >= 40:
            lo, hi = sorted(hist)[int(.4 * len(hist))], sorted(hist)[int(.6 * len(hist))]
            on = True if sp < lo else (False if sp > hi else on)
        pnl = (sp - spreads[-1]) / 100.0 * 0.01 if (on and spreads) else 0.0
        out.append([d, pnl]); spreads.append(sp)
    return out, spreads

def eq3(px):
    w = {"TLT": .6, "SHV": .4}
    closes = {s: {r[0]: r[1] for r in px[s]["rows"]} for s in w}
    dates = sorted(closes["TLT"])
    out, prev = [], None
    for d in dates:
        if any(d not in closes[s] for s in w):
            prev = None; continue
        if prev is None:
            prev = d; continue
        out.append([d, sum(k * (closes[s][d] / closes[s][prev] - 1) for s, k in w.items())])
        prev = d
    return out

# ---------- crypto ----------
def cr1(cp):
    closes = {s: {r[0]: r[1] for r in cp[s]} for s in ("LINK", "ONDO", "BTC")}
    dates = sorted(set(closes["LINK"]) & set(closes["ONDO"]) & set(closes["BTC"]))
    out = []
    for i in range(1, len(dates)):
        a, b = dates[i - 1], dates[i]
        rl = closes["LINK"][b] / closes["LINK"][a] - 1
        ro = closes["ONDO"][b] / closes["ONDO"][a] - 1
        rb = closes["BTC"][b] / closes["BTC"][a] - 1
        out.append([b, 0.5 * rl + 0.5 * ro - 0.5 * rb])
    return out

def cr2(fund, avg_min=0.10, today_min=0.15):
    """Funding harvest: spot long / perp short, earn daily funding when it is rich.
    Enter: 21d avg annualised >= 10% and today >= 15%; exit: 21d avg < 5%."""
    per = {}
    for sym in ("BTC", "ETH"):
        rows = dict((d, r) for d, r in fund[sym])
        for d, r in fund[sym]:
            per.setdefault(d, {})[sym] = r
    dates = sorted(per)
    out, active = [], {"BTC": False, "ETH": False}
    for i, d in enumerate(dates):
        if i < 21:
            continue
        hist = dates[max(0, i - 21):i]
        legs = []
        for sym in ("BTC", "ETH"):
            r = per[d].get(sym)
            if r is None: continue
            avg = statistics.fmean([per[x].get(sym, 0.0) for x in hist]) * 365
            today = r * 365
            if active[sym]:
                if avg < 0.05: active[sym] = False
            elif avg >= avg_min and today >= today_min:
                active[sym] = True
            if active[sym]:
                legs.append(r)
        out.append([d, (statistics.fmean(legs) if legs else 0.0) * 0.5])
    return out

def cr3(cp):
    """Regime-scaled beta: BTC/ETH 50/50. Scale 1.0 above 200d MA & vol <85th pct,
    0.5 below 200d MA (non-crisis), 0.2 when 21d vol >= 85th pct, else 0."""
    closes = {s: {r[0]: r[1] for r in cp[s]} for s in ("BTC", "ETH")}
    dates = sorted(set(closes["BTC"]) & set(closes["ETH"]))
    rets, out, vhist = [], [], []
    for i in range(1, len(dates)):
        a, b = dates[i - 1], dates[i]
        rs = [closes[s][b] / closes[s][a] - 1 for s in ("BTC", "ETH")]
        r = sum(rs) / 2
        rets.append(r)
        if i >= 201:
            ma = statistics.fmean([closes["BTC"][x] for x in dates[i - 200:i + 1]])
            v = statistics.pstdev(rets[-21:]) * math.sqrt(365) * 100
            vhist.append(v)
            above = closes["BTC"][b] > ma
            p85 = sorted(vhist[-365:])[int(.85 * len(vhist[-365:]))] if len(vhist) >= 30 else 1e9
            k = 1.0 if (above and v < p85) else (0.2 if v >= p85 else 0.5)
            out.append([b, k * r])
    return out

def main():
    px = load(WS / "memory" / "neutral" / "prices.json", {}) or {}
    px.update(load(WS / "memory" / "desk_anchors" / "prices.json", {}) or {})
    fund = load(WS / "memory" / "neutral" / "funding.json", {}) or {}
    cp = crypto_prices()
    d2, spreads = eq2(px)
    books = [
        ("EQ1 AI make-or-break 130/30", "equity", series(eq1(px)),
         "Long self-funded AI capex (NVDA/TSM/AVGO/ASML, 130%) vs debt-funded neoclouds (CRWV/BRUN/NBIS/APLD, 30%).",
         "Price-only, daily-rebalanced weights, gross of costs and borrow."),
        ("EQ2 Dispersion vol-cap", "equity", series(d2),
         "Long 8-name AI single-stock vol vs short QQQ vol; enter when the 21d realised vol spread is below its 40th percentile, flat above the 60th.",
         "PROXY: no options/IV data on this host. Marked in vol points at 1% of NAV per vol point; not option P&L."),
        ("EQ3 Rates & credit carry", "equity", series(eq3(px)),
         "60% TLT / 40% SHV, monthly rebalance.",
         "Price-only: coupons and credit spreads excluded, so carry is understated."),
        ("CR1 Tokenization vs BTC", "crypto", series(cr1(cp)),
         "Long LINK/ONDO 50/50 vs short 50% BTC notional, monthly rebalance.",
         "Hyperliquid daily closes; gross of funding and fees on the short leg."),
        ("CR2 Funding-spike harvest", "crypto", series(cr2(fund)),
         "Spot long / perp short BTC/ETH when 21d avg funding >= 10% APR and today >= 15%; exit when 21d avg < 5%.",
         "Funding accrual only (Binance daily funding); basis and fees ignored; 50% sleeve deployed."),
        ("CR3 Regime-scaled crypto beta", "crypto", series(cr3(cp)),
         "BTC/ETH 50/50; 1.0x above the 200d MA with vol <85th pct, 0.5x below, 0.2x in crisis.",
         "Daily closes; whipsaw and costs excluded."),
    ]
    prev = load(DIR / "paper.json", {}) or {}
    start = prev.get("start") or TODAY
    bt, paper = {"as_of": TODAY, "sleeves": {}}, {"start": start, "capital": 60000.0,
              "allocations": {}, "sleeves": {}}
    sens = st(series(cr2(fund, 0.05, 0.08)))
    for name, klass, daily, desc, caveat in books:
        bt["sleeves"][name] = {"class": klass, "desc": desc, "caveat": caveat,
                               "stats": st(daily), "daily": daily}
        if name.startswith("CR2"):
            bt["sleeves"][name]["sensitivity"] = {
                "rule": "enter 21d avg >= 5% APR and today >= 8%", "stats": sens}
        alloc = 10000.0
        paper["allocations"][name] = alloc
        seg = [r for r in daily if r[0] >= start]
        if not seg or seg[0][0] != start:
            seg = ([[start, daily[-1][1]]] + seg) if daily else [[start, 100.0]]
        base = seg[0][1]
        paper["sleeves"][name] = {"class": klass,
            "rows": [[d, round(alloc * (v / base - 1), 2), round(alloc * v / base, 2)] for d, v in seg]}
    (DIR / "backtest.json").write_text(json.dumps(bt))
    (DIR / "paper.json").write_text(json.dumps(paper))
    for name, v in bt["sleeves"].items():
        s = v["stats"]
        print(f"{name:34s} {v['class']:6s} tot {s['total_pct']:+7.2f}%  vol {s['vol_pct']:5.1f}%  dd {s['max_dd_pct']:6.2f}%  sharpe {s['sharpe']:+5.2f}  days {s['days']}")
    print("wrote", DIR / "backtest.json", "and", DIR / "paper.json")

if __name__ == "__main__":
    main()
