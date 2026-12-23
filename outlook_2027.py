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
import json, math, pathlib, statistics, sys, time, urllib.request
from datetime import datetime, timedelta, timezone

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
    """Daily closes for the crypto sleeves from Hyperliquid candles (cached per day)."""
    SYMS = ("LINK", "ONDO", "BTC", "ETH", "HYPE", "DOGE", "kPEPE", "kBONK", "WIF", "FARTCOIN")
    cache = load(DIR / "crypto_prices.json", {}) or {}
    if cache.get("date") == TODAY and all(cache.get(k) for k in SYMS):
        return cache
    out = {"date": TODAY}
    now = int(time.time() * 1000)
    for sym in SYMS:
        rows = []
        try:
            c = post({"type": "candleSnapshot", "req": {"coin": sym, "interval": "1d",
                      "startTime": now - 400 * 86400000, "endTime": now}})
            for x in c:
                d = datetime.fromtimestamp(x["t"] / 1000, __import__("datetime").timezone.utc).strftime("%Y-%m-%d")
                rows.append([d, float(x["c"])])
        except Exception as e:
            rows = (cache.get(sym) or [])
        time.sleep(0.15)
        out[sym] = rows
    (DIR / "crypto_prices.json").write_text(json.dumps(out))
    return out


UA_YAHOO = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15"}


def yahoo_daily(sym, rng="3y"):
    last_err = None
    j = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        u = "https://" + host + "/v8/finance/chart/" + sym + "?range=" + rng + "&interval=1d"
        try:
            j = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA_YAHOO), timeout=20).read())
            break
        except Exception as e:
            last_err = e
    if j is None:
        raise last_err
    res = j["chart"]["result"][0]
    ts, cl = res["timestamp"], res["indicators"]["quote"][0]["close"]
    rows = [[time.strftime("%Y-%m-%d", time.gmtime(t)), round(float(c), 4)] for t, c in zip(ts, cl) if c is not None]
    # Yahoo sometimes returns the newest daily bar with a null close while meta still
    # carries the settled session price (seen 2026-12-22: bar null, meta 76.12 @ 16:00 ET).
    meta = res.get("meta") or {}
    mts, mpx = meta.get("regularMarketTime"), meta.get("regularMarketPrice")
    if mts and mpx and ts:
        mday = time.strftime("%Y-%m-%d", time.gmtime(mts))
        if time.strftime("%Y-%m-%d", time.gmtime(ts[-1])) == mday and (not rows or rows[-1][0] < mday):
            rows.append([mday, round(float(mpx), 4)])
    return rows


def refresh_equity_extra():
    """Nightly refresh of the extra equity tickers (Yahoo). Keeps old rows on failure."""
    f = DIR / "eq_prices_extra.json"
    cache = load(f, {}) or {}
    # Refresh whenever the cache lacks the latest completed US close. A bare
    # "as_of == TODAY" guard froze stale rows all day when the first run of the
    # day happened before that evening's close landed (EQ4-EQ7 stuck at 12-21).
    def _last_date(rows_):
        ds = [r[0] for v in rows_.values() for r in v if r and r[0]]
        return max(ds) if ds else ""
    _now_us = datetime.now(timezone(timedelta(hours=-5)))
    _want = ((_now_us.date() if _now_us.hour >= 18 else _now_us.date() - timedelta(days=1))).isoformat()
    if cache.get("rows") and _last_date(cache["rows"]) >= _want:
        return cache["rows"]
    rows = dict(cache.get("rows") or {})
    syms = ["HYG", "LQD", "JAAA", "IGV", "MCO", "SPGI", "PYPL", "FIS", "GPN", "LLY", "GE", "MSI", "JPM", "V", "QQQ"]
    for i, s in enumerate(syms):
        try:
            rows[s] = yahoo_daily(s)
            time.sleep(1.2)
        except Exception as e:
            print("equity refresh fail", s, str(e)[:60])
    f.write_text(json.dumps({"as_of": TODAY, "rows": rows}))
    return rows


def refresh_irx():
    """Nightly refresh of the 13-week T-bill yield series."""
    f = DIR / "irx.json"
    cache = load(f, []) or []
    if cache and cache[-1][0] >= TODAY:
        return cache
    try:
        rows = yahoo_daily("%5EIRX")
        if rows:
            f.write_text(json.dumps(rows))
            return rows
    except Exception as e:
        print("irx refresh fail", str(e)[:60])
    return cache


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


LEGS = {
 "EQ1": [("Long", "NVDA", "32.5%", "self-funded AI capex"), ("Long", "TSM", "32.5%", "foundry monopoly"),
         ("Long", "AVGO", "32.5%", "custom silicon"), ("Long", "ASML", "32.5%", "EUV tooling"),
         ("Short", "CRWV", "9%", "debt-funded neocloud"), ("Short", "BRUN", "9%", "debt-funded neocloud"),
         ("Short", "NBIS", "6%", "debt-funded neocloud"), ("Short", "APLD", "6%", "debt-funded neocloud")],
 "EQ2": [("Long", "NVDA/AMD/AVGO/TSM/MU/MSFT/GOOGL/AMZN", "12.5% each", "single-stock 1m straddles (vol-cap proxy)"),
         ("Short", "QQQ", "100% notional", "index 1m straddle, vega-matched")],
 "EQ3": [("Long", "TLT", "60%", "5-20y Treasuries duration"), ("Long", "SHV", "40%", "short T-bills / cash")],
 "EQ4": [("Long", "LLY", "25%", "healthcare broadening"), ("Long", "GE", "25%", "industrial broadening"),
         ("Long", "MSI", "25%", "industrial tech"), ("Long", "JPM", "25%", "financials broadening"),
         ("Short", "QQQ", "25%", "mega-tech concentration"), ("Short", "IGV", "25%", "software concentration")],
 "EQ5": [("Long", "V", "33.3%", "payment toll"), ("Long", "MCO", "33.3%", "ratings toll"), ("Long", "SPGI", "33.3%", "ratings toll"),
         ("Short", "PYPL", "33.3%", "weaker payments"), ("Short", "FIS", "33.3%", "weaker payments"), ("Short", "GPN", "33.3%", "weaker payments")],
 "EQ6": [("Long", "JAAA", "50%", "AAA CLO floating"), ("Long", "LQD", "50%", "IG credit"), ("Short", "HYG", "50%", "high-yield junk")],
 "EQ7": [("Long", "LLY", "26%", "compounder"), ("Long", "COST", "26%", "compounder"), ("Long", "V", "26%", "compounder"),
         ("Long", "MA", "26%", "compounder"), ("Long", "SPGI", "26%", "compounder"),
         ("Short", "KSS", "10%", "junk"), ("Short", "M", "10%", "junk"), ("Short", "BBWI", "10%", "junk")],
 "CR1": [("Long", "LINK", "50%", "oracle fee revenue"), ("Long", "ONDO", "50%", "tokenised T-bills"), ("Short", "BTC", "50% notional", "beta hedge")],
 "CR2": [("Long", "BTC spot", "50%", "basis leg"), ("Long", "ETH spot", "50%", "basis leg"),
         ("Short", "BTC perp", "50%", "funding leg"), ("Short", "ETH perp", "50%", "funding leg")],
 "CR3": [("Long", "BTC", "50%", "beta, scaled 1.0/0.5/0.2"), ("Long", "ETH", "50%", "beta, scaled 1.0/0.5/0.2")],
 "CR4": [("Long", "BTC spot", "100%", "basis leg"), ("Short", "BTC perp", "100%", "funding leg, always on")],
 "CR5": [("Long", "USDC / tokenised T-bill", "100%", "yield at 13-week bill rate")],
 "CR6": [("Long", "Meteora DLMM LP (HYPE/SOL-USDC)", "100%", "LP fees net of divergence")],
 "CR7": [("Long", "HYPE", "100%", "venue token with fee revenue"),
         ("Short", "DOGE", "10%", "no cash flow"), ("Short", "kPEPE", "10%", "no cash flow"), ("Short", "kBONK", "10%", "no cash flow"),
         ("Short", "WIF", "10%", "no cash flow"), ("Short", "FARTCOIN", "10%", "no cash flow")],
}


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


# ---------- new 2027 sleeves ----------
def eq_weights(longs, shorts, prices):
    """Daily-rebalanced long/short weights of NAV; returns [[date, ret]]."""
    def norm(v):
        rows = v.get("rows") if isinstance(v, dict) else v
        return {r[0]: r[1] for r in (rows or [])}
    closes = {s: norm(prices[s]) for s in list(longs) + list(shorts) if s in prices}
    dates = sorted(set.intersection(*[set(closes[s]) for s in closes]))
    out = []
    for i in range(1, len(dates)):
        a, b = dates[i - 1], dates[i]
        r = sum(w * (closes[s][b] / closes[s][a] - 1) for s, w in longs.items())
        r -= sum(w * (closes[s][b] / closes[s][a] - 1) for s, w in shorts.items())
        out.append([b, r])
    return out


def alt_prices():
    d = load(DIR / "eq_prices_extra.json", {}) or {}
    rows = d.get("rows") or {}
    return {s: v for s, v in rows.items()}


def cr4(fund):
    """Always-on BTC basis carry: long spot BTC / short perp, earn daily funding."""
    by = {}
    for d, r in fund["BTC"]:
        by[d] = by.get(d, 0) + r
    ds = sorted(by)
    return [[ds[i], by[ds[i]]] for i in range(1, len(ds))]


def cr5(irx):
    """Stablecoin / tokenised T-bill yield: daily accrual at the 13-week bill yield."""
    out = []
    for i in range(1, len(irx)):
        d, y = irx[i]
        out.append([d, (float(y) / 100.0) / 365.0])
    return out


def cr6(meteora):
    weeks = [w for w in (meteora.get("weeks") or []) if w.get("nav_close")]
    weeks = sorted(weeks, key=lambda w: w.get("date") or "")
    out = []
    for i in range(1, len(weeks)):
        a, b = weeks[i - 1]["nav_close"], weeks[i]["nav_close"]
        if a:
            out.append([weeks[i]["date"], b / a - 1])
    return out


def cr7(cp):
    """Long HYPE (venue) vs equal-weight short of no-cash-flow alts."""
    shorts = ["DOGE", "kPEPE", "kBONK", "WIF", "FARTCOIN"]
    cl = {s: {r[0]: r[1] for r in cp[s]} for s in ["HYPE"] + shorts if cp.get(s)}
    dates = sorted(set.intersection(*[set(cl[s]) for s in cl]))
    out = []
    for i in range(1, len(dates)):
        a, b = dates[i - 1], dates[i]
        rh = cl["HYPE"][b] / cl["HYPE"][a] - 1
        rs = sum(cl[s][b] / cl[s][a] - 1 for s in shorts if s in cl) / max(len([s for s in shorts if s in cl]), 1)
        out.append([b, rh - 0.5 * rs])
    return out

def merge_combined():
    """Rebuild combined backtest.json / paper.json from the two per-class worker files (run after both workers finish)."""
    cbt = {"as_of": TODAY, "sleeves": {}}
    cpp = {"start": TODAY, "capital": 0.0, "allocations": {}, "sleeves": {}}
    for c in ("equity", "crypto"):
        b = load(DIR / ("backtest_" + c + ".json"), {}) or {}
        q = load(DIR / ("paper_" + c + ".json"), {}) or {}
        cbt["sleeves"].update(b.get("sleeves") or {})
        cpp["sleeves"].update(q.get("sleeves") or {})
        cpp["allocations"].update(q.get("allocations") or {})
        cpp["capital"] += q.get("capital") or 0.0
        if q.get("start"):
            cpp["start"] = min(cpp["start"], q["start"])
    (DIR / "backtest.json").write_text(json.dumps(cbt))
    (DIR / "paper.json").write_text(json.dumps(cpp))
    print("merged combined backtest.json/paper.json: %d sleeves, capital %.0f" % (len(cbt["sleeves"]), cpp["capital"]))


def main(cls=None):
    if cls == "merge":
        merge_combined()
        return
    px = load(WS / "memory" / "neutral" / "prices.json", {}) or {}
    px.update(load(WS / "memory" / "desk_anchors" / "prices.json", {}) or {})
    fund = load(WS / "memory" / "neutral" / "funding.json", {}) or {}
    cp = crypto_prices() if cls in (None, "crypto") else (load(DIR / "crypto_prices.json", {}) or {})
    d2, spreads = eq2(px) if cls in (None, "equity") else ([], [])
    xp = refresh_equity_extra() if cls in (None, "equity") else ((load(DIR / "eq_prices_extra.json", {}) or {}).get("rows") or {})
    xo = dict(px); xo.update(xp)
    irx = refresh_irx() if cls in (None, "crypto") else (load(DIR / "irx.json", []) or [])
    meteor = load(WS / "strategies" / "meteora-dlmm" / "pnl_state.json", {}) or {}
    books = [
        ("EQ4 Broadening vs mega-tech", "equity", series(eq_weights({"LLY": .25, "GE": .25, "MSI": .25, "JPM": .25}, {"QQQ": .25, "IGV": .25}, xo)),
         "Long LLY/GE/MSI/JPM 100% (25% each), short QQQ/IGV 50% (25% each); net long 50% of NAV.",
         "Yahoo daily closes; price-only, gross of costs and borrow."),
        ("EQ5 Market-neutral portable alpha", "equity", series(eq_weights({"V": 1/3, "MCO": 1/3, "SPGI": 1/3}, {"PYPL": 1/3, "FIS": 1/3, "GPN": 1/3}, xo)),
         "Long the tollbooths V/MCO/SPGI 100% (payment-network and ratings/data tolls: asset-light, pricing power), short the weaker payments PYPL/FIS/GPN 100% (price competition, integration drag, no toll); net 0, gross 200%.",
         "Price-only: dividends excluded and a short leg pays them, so live is worse; equal-weighted, daily rebalanced (turnover/borrow ignored); 5 names. Ratings legs need debt issuance - a credit freeze hits both long legs at once."),
        ("EQ6 Credit RV safe vs junk", "equity", series(eq_weights({"JAAA": .5, "LQD": .5}, {"HYG": .5}, xo)),
         "Long JAAA/LQD 50/50 (100%), short HYG 50%; profits from the quality spread.",
         "Price-only: coupons and credit carry excluded, which is most of a credit RV return. Treat as a spread-direction proxy."),
        ("EQ7 130/30 compounders", "equity", series(eq_weights({"LLY": .26, "COST": .26, "V": .26, "MA": .26, "SPGI": .26}, {"KSS": .10, "M": .10, "BBWI": .10}, xo)),
         "Long compounders LLY/COST/V/MA/SPGI at 130%, short junk KSS/M/BBWI at 30%.",
         "Price-only, gross of costs and borrow."),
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
        ("CR4 BTC basis carry (always-on)", "crypto", series(cr4(fund)),
         "Long spot BTC / short perp, earn funding every day regardless of level.",
         "Funding accrual only (Binance daily funding); basis, fees and liquidation risk ignored."),
        ("CR5 Stablecoin / tokenised T-bill", "crypto", series(cr5(irx)),
         "Stablecoin or tokenised T-bill holding: daily accrual at the 13-week bill yield.",
         "Yield series: 13-week T-bill index (^IRX). Assumes 1:1 redemption, no issuer or smart-contract risk."),
        ("CR6 Meteora DLMM LP fees", "crypto", series(cr6(meteor)),
         "DLMM LP fees net of divergence loss, weekly paper NAV from the live Meteora sleeve.",
         "Weekly marks, net of divergence; impermanent loss and rebalance slippage already in the series."),
        ("CR7 HYPE vs no-cash-flow alts", "crypto", series(cr7(cp)),
         "Long HYPE (venue/cash-flow token) vs equal-weight short DOGE/kPEPE/kBONK/WIF/FARTCOIN 50% notional.",
         "Hyperliquid daily closes; gross of funding and fees on the short leg."),
        ("CR3 Regime-scaled crypto beta", "crypto", series(cr3(cp)),
         "BTC/ETH 50/50; 1.0x above the 200d MA with vol <85th pct, 0.5x below, 0.2x in crisis.",
         "Daily closes; whipsaw and costs excluded."),
    ]
    if cls:
        books = [b for b in books if b[1] == cls]
    suffix = ("_" + cls) if cls else ""
    prev = load(DIR / ("paper" + suffix + ".json"), {}) or {}
    start = prev.get("start") or TODAY
    bt, paper = {"as_of": TODAY, "sleeves": {}}, {"start": start, "capital": 10000.0 * len(books),
              "allocations": {}, "sleeves": {}}
    sens = st(series(cr2(fund, 0.05, 0.08)))
    for name, klass, daily, desc, caveat in books:
        key = name.split(" ")[0]
        bt["sleeves"][name] = {"class": klass, "key": key, "desc": desc, "caveat": caveat,
                               "legs": LEGS.get(key, []), "stats": st(daily), "daily": daily}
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
    (DIR / ("backtest" + suffix + ".json")).write_text(json.dumps(bt))
    (DIR / ("paper" + suffix + ".json")).write_text(json.dumps(paper))
    for name, v in bt["sleeves"].items():
        s = v["stats"]
        print(f"{name:34s} {v['class']:6s} tot {s['total_pct']:+7.2f}%  vol {s['vol_pct']:5.1f}%  dd {s['max_dd_pct']:6.2f}%  sharpe {s['sharpe']:+5.2f}  days {s['days']}")
    print("wrote", DIR / "backtest.json", "and", DIR / "paper.json")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
