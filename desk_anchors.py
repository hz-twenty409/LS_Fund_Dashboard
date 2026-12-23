#!/usr/bin/env python3
"""desk_anchors.py - illustrative backtest of the long/short desk anchors.

Three anchors from the 2026-12-21 desk proposal, with explicit illustrative
baskets (edit memory/desk_anchors/config.json to change). Daily closes from
Yahoo, daily rebalanced to target weights, gross of costs and borrow, no
leverage beyond the stated gross. Output: memory/desk_anchors/backtest.json
"""
import json, pathlib, datetime, urllib.request

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
DIR = WS / "memory/desk_anchors"
CFG = DIR / "config.json"
OUT = DIR / "backtest.json"
PRICES = DIR / "prices.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()

def fetch_prices(syms):
    cache = {}
    if PRICES.exists():
        try:
            cache = json.loads(PRICES.read_text())
        except Exception:
            cache = {}
    changed = False
    for s in syms:
        c = cache.get(s)
        if c and c.get("date") == TODAY:
            continue
        import sys as _sys
        _sys.path.insert(0, "/home/hanzhong/.openclaw/workspace")
        import markets_data as _md
        rows = [[d, float(v)] for d, v in _md.yahoo(s, "5y", "1d")]
        cache[s] = {"date": TODAY, "rows": rows}
        changed = True
    if changed:
        PRICES.parent.mkdir(parents=True, exist_ok=True)
        PRICES.write_text(json.dumps(cache))
    return cache

def stats(series):
    """series: [(date, index_value)] ascending"""
    vals = [v for _, v in series]
    if len(vals) < 2:
        return {}
    rets = [vals[i] / vals[i - 1] - 1 for i in range(1, len(vals))]
    n = len(vals)
    yrs = n / 252.0
    tot = vals[-1] / vals[0] - 1
    cagr = (vals[-1] / vals[0]) ** (1 / yrs) - 1 if yrs > 0 else 0
    peak, mdd = vals[0], 0.0
    for v in vals:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / max(len(rets) - 1, 1)
    vol = var ** 0.5 * (252 ** 0.5)
    sharpe = (mean * 252) / vol if vol else 0
    return dict(total=tot * 100, cagr=cagr * 100, mdd=mdd * 100, vol=vol * 100, sharpe=sharpe, days=n)

def beta_corr(port, bench):
    """both: [(date, ret)] aligned"""
    xs = [b for _, b in bench]
    ys = [p for _, p in port]
    n = len(xs)
    if n < 20:
        return None, None
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / n
    vx = sum((x - mx) ** 2 for x in xs) / n
    vy = sum((y - my) ** 2 for y in ys) / n
    return (cov / vx if vx else None), (cov / (vx * vy) ** 0.5 if vx and vy else None)

def run_anchor(name, a, cache):
    lw, sw = a["longs"], a.get("shorts") or {}
    syms = list(lw) + list(sw)
    closes = {}
    for s in syms:
        rows = cache[s]["rows"]
        closes[s] = dict(rows)
    # common dates from the latest inception among constituents
    start = max(min(closes[s]) for s in syms)
    cset = set(closes[syms[0]])
    for s in syms[1:]:
        cset &= set(closes[s])
    common = sorted(cset)
    common = [d for d in common if d >= start]
    if len(common) < 30:
        print("skip", name, "too short")
        return None
    lg = sum(lw.values()) or 1.0
    sg = sum(sw.values()) or 0.0
    wl = {s: v / lg * a.get("long_gross", 1.0) for s, v in lw.items()}
    ws = {s: v / (sg or 1.0) * a.get("short_gross", 0.0) for s, v in sw.items()} if sw else {}
    idx = 100.0
    series = [(common[0], idx)]
    dret = []
    prev = {s: closes[s][common[0]] for s in syms}
    for d in common[1:]:
        r = 0.0
        for s in syms:
            px = closes[s][d]
            rr = px / prev[s] - 1
            prev[s] = px
            if s in wl:
                r += wl[s] * rr
            else:
                r -= ws[s] * rr
        idx *= (1 + r)
        series.append((d, idx))
        dret.append((d, r))
    st = stats(series)
    st.update(name=name, label=a.get("label", name), start=common[0], end=common[-1],
              long_gross=a.get("long_gross", 1.0), short_gross=a.get("short_gross", 0.0),
              longs=lw, shorts=sw)
    # weekly points (Fridays) for charts
    wk = []
    last_seen = None
    for i, (d, v) in enumerate(series):
        wd = datetime.date.fromisoformat(d).weekday()
        nxt = series[i + 1][0] if i + 1 < len(series) else None
        if wd == 4 or nxt is None:
            wk.append([d, round(v, 3)])
    st["weekly"] = wk
    st["daily_rets"] = [[d, r] for d, r in dret]
    return st

def main():
    cfg = json.loads(CFG.read_text())
    all_syms = set()
    for a in cfg["anchors"].values():
        all_syms |= set(a["longs"]) | set(a.get("shorts") or {})
    cache = fetch_prices(sorted(all_syms))
    # benchmark returns
    bench = {}
    for b in ["SPY", "QQQ"]:
        rows = cache[b]["rows"] if b in cache else None
        if rows is None:
            cache = fetch_prices(sorted(all_syms | {"SPY", "QQQ"}))
            rows = cache[b]["rows"]
        m = {}
        prev = rows[0][1]
        for d, v in rows[1:]:
            m[d] = v / prev - 1
            prev = v
        bench[b] = m
    out = {"generated": TODAY, "anchors": []}
    for name, a in cfg["anchors"].items():
        st = run_anchor(name, a, fetch_prices(sorted(all_syms | {"SPY", "QQQ"})))
        if not st:
            continue
        for b in ("SPY", "QQQ"):
            dates = [d for d, _ in st["daily_rets"]]
            pr = [(d, r) for d, r in st["daily_rets"] if d in bench[b]]
            br = [(d, bench[b][d]) for d in dates if d in bench[b]]
            bta, cor = beta_corr(pr, br)
            st["beta_" + b] = bta
            st["corr_" + b] = cor
            # benchmark total over same window
            rows = cache[b]["rows"]
            b0 = rows[0][0]
            m = dict(rows)
            lo = [d for d in sorted(m) if d <= st["start"]]
            hi = [d for d in sorted(m) if d <= st["end"]]
            if lo and hi:
                st["ret_" + b] = (m[hi[-1]] / m[lo[-1]] - 1) * 100
        out["anchors"].append(st)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    for s in out["anchors"]:
        print(s["name"], s["start"], "->", s["end"], "tot %.1f%%" % s["total"], "mdd %.1f%%" % s["mdd"], "sharpe %.2f" % s["sharpe"], "SPY %.1f%%" % s.get("ret_SPY", 0))

if __name__ == "__main__":
    main()
