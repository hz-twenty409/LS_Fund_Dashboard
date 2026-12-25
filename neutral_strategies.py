#!/usr/bin/env python3
"""neutral_strategies.py - backtests + paper ledger for neutral sleeves, crypto sleeves, regime overlay.

Sleeves:
  s1_carry BTC      : long spot BTC + short BTC perp (funding - basis change)
  s1_carry ETH      : same for ETH
  s2 pairs          : AVGO/NVDA, TSM/NVDA, MSI/NVDA z-score mean reversion
  s3 quality neutral: quality vs junk baskets hedged with SPY
  s4 SMH/QQQ        : long SMH short beta*QQQ
  crypto pair       : ETH/BTC z-score mean reversion
  regime            : SPY 200d trend + vol percentile -> exposure scalar on 60/40
Output: memory/neutral/backtest.json, memory/neutral/paper.json
"""
import json, pathlib, datetime, urllib.request, math

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
DIR = WS / "memory/neutral"
PRICES = DIR / "prices.json"
CRYPTO_PRICES = DIR / "crypto_prices.json"
FUNDING = DIR / "funding.json"
OUT = DIR / "backtest.json"
PAPER = DIR / "paper.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
UNIVERSE = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AVGO", "TSLA", "JPM", "V", "MA", "COST", "WMT", "PG", "JNJ", "UNH", "HD", "DIS", "NFLX", "AMD", "PEP", "KO", "MRK", "ABBV", "LLY", "XOM", "CVX", "BAC", "WFC", "CSCO", "ADBE", "CRM", "INTC", "QCOM", "TXN", "MU", "AMAT", "LRCX", "KLAC", "BA", "CAT", "GE", "HON", "MCD", "NKE", "TGT", "LOW", "GS", "MS"]
TICKERS = ["SPY", "QQQ", "TLT", "SHV", "SMH", "TSM", "MSI", "M", "KSS", "BBWI"] + UNIVERSE
PAPER_START = "2026-12-21"
SLEEVE_CAP = 10000.0   # Hz 2026-12-21: $10k sleeve per strategy for testing
PAPER_CAP = SLEEVE_CAP * 7

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def load(p, default=None):
    try:
        return json.loads(pathlib.Path(p).read_text())
    except Exception:
        return default

def get_prices():
    cache = load(PRICES, {}) or {}
    changed = False
    for s in TICKERS:
        c = cache.get(s)
        if c and c.get("date") == TODAY:
            continue
        j = fetch("https://query2.finance.yahoo.com/v8/finance/chart/" + s + "?range=5y&interval=1d")
        r = j["chart"]["result"][0]
        ts = r["timestamp"]
        q = r["indicators"]["quote"][0]
        adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
        rows = []
        for i, t in enumerate(ts):
            v = adj[i]
            if v is None:
                continue
            rows.append([datetime.datetime.fromtimestamp(t, tz=datetime.timezone.utc).date().isoformat(), float(v)])
        cache[s] = {"date": TODAY, "rows": rows}
        changed = True
    if changed:
        PRICES.parent.mkdir(parents=True, exist_ok=True)
        PRICES.write_text(json.dumps(cache))
    return cache

def get_crypto():
    cache = load(CRYPTO_PRICES, {}) or {}
    if cache.get("date") == TODAY and cache.get("btc") and cache.get("eth"):
        return {"BTC": {"rows": cache["btc"]}, "ETH": {"rows": cache["eth"]}}
    out = dict(cache)
    for sym, cid in (("btc", "bitcoin"), ("eth", "ethereum")):
        j = fetch("https://api.coingecko.com/api/v3/coins/" + cid + "/market_chart?vs_currency=usd&days=365&interval=daily")
        out[sym] = [[datetime.datetime.fromtimestamp(p[0] / 1000, tz=datetime.timezone.utc).date().isoformat(), p[1]] for p in j["prices"]]
    out["date"] = TODAY
    DIR.mkdir(parents=True, exist_ok=True)
    CRYPTO_PRICES.write_text(json.dumps(out))
    return {"BTC": {"rows": out["btc"]}, "ETH": {"rows": out["eth"]}}

def get_funding():
    cache = load(FUNDING, {}) or {}
    if cache.get("date") == TODAY and cache.get("BTC") and cache.get("ETH"):
        return cache
    out = dict(cache)
    for sym in ("BTCUSDT", "ETHUSDT"):
        rows = []
        start = int(datetime.datetime(2024, 12, 1).timestamp() * 1000)
        while True:
            j = fetch("https://fapi.binance.com/fapi/v1/fundingRate?symbol=" + sym + "&limit=1000&startTime=" + str(start))
            if not j:
                break
            rows += [[datetime.datetime.fromtimestamp(x["fundingTime"] / 1000, tz=datetime.timezone.utc).date().isoformat(), float(x["fundingRate"])] for x in j]
            if len(j) < 1000:
                break
            start = j[-1]["fundingTime"] + 1
        out[sym.replace("USDT", "")] = rows
    out["date"] = TODAY
    DIR.mkdir(parents=True, exist_ok=True)
    FUNDING.write_text(json.dumps(out))
    return out

def daily_closes(px, syms):
    cs = {s: dict(px[s]["rows"]) for s in syms}
    ds = set(cs[syms[0]])
    for s in syms[1:]:
        ds &= set(cs[s])
    return sorted(ds), cs

def stats(idx_series):
    vals = [v for _, v in idx_series]
    if len(vals) < 2:
        return {}
    rets = [vals[i] / vals[i - 1] - 1 for i in range(1, len(vals))]
    tot = vals[-1] / vals[0] - 1
    # 2026-12-25 fix: annualise from the actual calendar span, not len/252.
    # The carry sleeves are daily-calendar series (365 pts/yr) — len/252 treated one
    # year as 1.45 yrs and understated their CAGR; trading-day series are unchanged.
    try:
        _d0 = datetime.date.fromisoformat(str(idx_series[0][0])[:10])
        _d1 = datetime.date.fromisoformat(str(idx_series[-1][0])[:10])
        yrs = max((_d1 - _d0).days / 365.25, 1e-9)
        ppy = min(max(len(vals) / yrs, 1.0), 400.0)
    except Exception:
        yrs = len(vals) / 252.0
        ppy = 252.0
    cagr = (vals[-1] / vals[0]) ** (1 / yrs) - 1 if yrs > 0 else 0
    peak, mdd = vals[0], 0.0
    for v in vals:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / max(len(rets) - 1, 1)
    vol = (var ** 0.5) * (ppy ** 0.5)
    return dict(total=tot * 100, cagr=cagr * 100, mdd=mdd * 100, vol=vol * 100,
                sharpe=(mean * ppy / vol) if vol else 0, days=len(vals),
                start=idx_series[0][0], end=idx_series[-1][0])

def weekly(series):
    out = []
    for i, (d, v) in enumerate(series):
        nxt = series[i + 1][0] if i + 1 < len(series) else None
        if datetime.date.fromisoformat(d).weekday() == 4 or nxt is None:
            out.append([d, round(v, 3)])
    return out

# ---------- S1 funding carry ----------
def s1_carry(spot_rows, funding_rows):
    spot = dict(spot_rows)
    fday = {}
    for d, r in funding_rows:
        fday[d] = fday.get(d, 0.0) + r
    dates = [d for d in sorted(spot) if d in fday and d >= "2024-12-01"]
    if len(dates) < 30:
        return None
    idx = 100.0
    series = [(dates[0], idx)]
    for d in dates[1:]:
        idx *= (1 + fday.get(d, 0.0))
        series.append((d, idx))
    st = stats(series)
    st["avg_annual"] = (sum(fday[d] for d in dates[1:]) / max(len(dates) - 1, 1) * 365) * 100
    st["weekly"] = weekly(series)
    st["daily"] = series
    return st

# ---------- S2 pairs ----------
def pair_bt(a, b, px, lookback=30, beta_win=60, entry=1.5, ex=0.5):
    dates, cs = daily_closes(px, [a, b])
    if len(dates) < 200:
        return None
    A = [cs[a][d] for d in dates]
    B = [cs[b][d] for d in dates]
    rA = [0.0] + [A[i] / A[i - 1] - 1 for i in range(1, len(A))]
    rB = [0.0] + [B[i] / B[i - 1] - 1 for i in range(1, len(B))]
    logA = [math.log(x) for x in A]
    logB = [math.log(x) for x in B]
    betas, spreads = [], []
    for i in range(len(dates)):
        if i < beta_win:
            betas.append(1.0)
            spreads.append(0.0)
            continue
        xs, ys = rB[i - beta_win:i], rA[i - beta_win:i]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        var = sum((x - mx) ** 2 for x in xs)
        bt = cov / var if var else 1.0
        betas.append(bt)
        spreads.append(logA[i] - bt * logB[i])
    zs = []
    for i in range(len(dates)):
        if i < beta_win + lookback:
            zs.append(0.0)
            continue
        w = spreads[i - lookback:i]
        m = sum(w) / len(w)
        sd = (sum((x - m) ** 2 for x in w) / len(w)) ** 0.5
        zs.append((spreads[i] - m) / sd if sd else 0.0)
    pos = 0
    idx = 100.0
    series, dser = [], []
    trades = 0
    for i in range(1, len(dates)):
        if i >= beta_win + lookback:
            if pos == 0:
                if zs[i] > entry:
                    pos = -1; trades += 1
                elif zs[i] < -entry:
                    pos = 1; trades += 1
            else:
                if abs(zs[i]) < ex:
                    pos = 0
        r = pos * (rA[i] - betas[i - 1] * rB[i])
        idx *= (1 + r)
        dser.append((dates[i], idx))
        if i % 5 == 0 or i == len(dates) - 1:
            series.append((dates[i], idx))
    st = stats(series)
    st["trades"] = trades
    st["pair"] = a + "/" + b
    st["weekly"] = weekly(series)
    st["daily"] = dser
    return st

# ---------- S3 quality minus junk, beta-neutral ----------
def s3_quality(px, q=("V", "MA", "COST", "MSFT"), j=("M", "KSS", "BBWI"), beta_win=60):
    dates, cs = daily_closes(px, list(q) + list(j) + ["SPY"])
    if len(dates) < 200:
        return None
    def ret(sym):
        v = [cs[sym][d] for d in dates]
        return [0.0] + [v[i] / v[i - 1] - 1 for i in range(1, len(v))]
    rq = {x: ret(x) for x in q}
    rj = {x: ret(x) for x in j}
    rspy = ret("SPY")
    idx = 100.0
    series, dser = [], []
    for i in range(1, len(dates)):
        rlong = sum(rq[x][i] for x in q) / len(q)
        rshort = sum(rj[x][i] for x in j) / len(j)
        raw = 0.5 * rlong - 0.5 * rshort
        if i >= beta_win + 20:
            xs = [0.5 * sum(rq[x][k] for x in q) / len(q) - 0.5 * sum(rj[x][k] for x in j) / len(j) for k in range(i - beta_win, i)]
            ys = [rspy[k] for k in range(i - beta_win, i)]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
            var = sum((x - mx) ** 2 for x in xs)
            beta = cov / var if var else 0.0
        else:
            beta = 0.0
        r = raw - beta * rspy[i]
        idx *= (1 + r)
        dser.append((dates[i], idx))
        if i % 5 == 0 or i == len(dates) - 1:
            series.append((dates[i], idx))
    st = stats(series)
    st["weekly"] = weekly(series)
    st["daily"] = dser
    return st

# ---------- S4 SMH/QQQ beta match ----------
def s4_beta_match(px, a="SMH", b="QQQ", beta_win=60):
    dates, cs = daily_closes(px, [a, b])
    if len(dates) < 200:
        return None
    A = [cs[a][d] for d in dates]
    B = [cs[b][d] for d in dates]
    rA = [0.0] + [A[i] / A[i - 1] - 1 for i in range(1, len(A))]
    rB = [0.0] + [B[i] / B[i - 1] - 1 for i in range(1, len(B))]
    idx = 100.0
    series = []
    for i in range(1, len(dates)):
        if i < beta_win:
            series.append((dates[i], idx))
            continue
        xs, ys = rB[i - beta_win:i], rA[i - beta_win:i]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        var = sum((x - mx) ** 2 for x in xs)
        bt = cov / var if var else 1.0
        idx *= (1 + rA[i] - bt * rB[i])
        series.append((dates[i], idx))
    st = stats(series)
    st["weekly"] = weekly(series)
    st["daily"] = series
    return st

def factor_lowvol_mom(px, univ, mom_skip=21, mom_look=252, vol_look=60, rebal=21, n_side=10):
    dates, cs = daily_closes(px, univ)
    if len(dates) < 320:
        return None
    P = {x: [cs[x][d] for d in dates] for x in univ}
    def mom_vol(i, x):
        if i < mom_look:
            return None
        m = P[x][i - mom_skip] / P[x][i - mom_look] - 1
        rr = [P[x][j] / P[x][j - 1] - 1 for j in range(i - vol_look, i)]
        mean = sum(rr) / len(rr)
        sd = (sum((r - mean) ** 2 for r in rr) / len(rr)) ** 0.5
        return m, sd
    idx = 100.0
    series, dser = [], []
    weights = {}
    next_rebal = 0
    for i in range(1, len(dates)):
        if i >= 320 and i >= next_rebal:
            mv = []
            for x in univ:
                z = mom_vol(i, x)
                if z:
                    mv.append((x, z[0], z[1]))
            if len(mv) >= 4 * n_side:
                rm = {x: k for k, (x, _, _) in enumerate(sorted(mv, key=lambda t: t[1]))}
                rv = {x: k for k, (x, _, _) in enumerate(sorted(mv, key=lambda t: t[2]))}
                score = sorted(mv, key=lambda t: -(rm[t[0]] + rv[t[0]]))
                longs = [t[0] for t in score[:n_side]]
                shorts = [t[0] for t in score[-n_side:]]
                weights = {}
                for x in longs:
                    weights[x] = weights.get(x, 0) + 0.5 / n_side
                for x in shorts:
                    weights[x] = weights.get(x, 0) - 0.5 / n_side
            next_rebal = i + rebal
        r = 0.0
        for x, w in weights.items():
            r += w * (P[x][i] / P[x][i - 1] - 1)
        idx *= (1 + r)
        dser.append((dates[i], idx))
        if i % 5 == 0 or i == len(dates) - 1:
            series.append((dates[i], idx))
    st = stats(series)
    st["weekly"] = weekly(series)
    st["daily"] = dser
    return st

# ---------- regime overlay ----------
def regime_backtest(px):
    dates, cs = daily_closes(px, ["SPY", "TLT", "SHV"])
    S = [cs["SPY"][d] for d in dates]
    T = [cs["TLT"][d] for d in dates]
    H = [cs["SHV"][d] for d in dates]
    rS = [0.0] + [S[i] / S[i - 1] - 1 for i in range(1, len(S))]
    rT = [0.0] + [T[i] / T[i - 1] - 1 for i in range(1, len(T))]
    rH = [0.0] + [H[i] / H[i - 1] - 1 for i in range(1, len(H))]
    regime = []
    idx_sw = idx_st = 100.0
    series_sw, series_st, series_spy = [], [], []
    cur = "R1"
    for i in range(len(dates)):
        if i < 260:
            regime.append(None)
            if i >= 1:
                idx_st *= 1 + (0.6 * rS[i] + 0.4 * rT[i])
                idx_sw *= 1 + (0.6 * rS[i] + 0.4 * rT[i])
                series_sw.append((dates[i], idx_sw)); series_st.append((dates[i], idx_st))
                series_spy.append((dates[i], S[i] / S[260] * 100))
            continue
        ma = sum(S[i - 200:i]) / 200
        rets = [S[j] / S[j - 1] - 1 for j in range(i - 20, i)]
        m = sum(rets) / 20
        sd = (sum((x - m) ** 2 for x in rets) / 20) ** 0.5 * (252 ** 0.5)
        hist = []
        for k in range(max(20, i - 504), i, 5):
            rr = [S[j] / S[j - 1] - 1 for j in range(k - 20, k)]
            mm = sum(rr) / 20
            hist.append((sum((x - mm) ** 2 for x in rr) / 20) ** 0.5 * (252 ** 0.5))
        pct = sum(1 for h in hist if h < sd) / len(hist) if hist else 0.5
        if pct > 0.85:
            cur = "R3"
        elif S[i] < ma:
            cur = "R2"
        else:
            cur = "R1"
        regime.append(cur)
        e = {"R1": 1.0, "R2": 0.5, "R3": 0.2}[cur]
        r6040 = 0.6 * rS[i] + 0.4 * rT[i]
        idx_sw *= 1 + (e * r6040 + (1 - e) * rH[i])
        idx_st *= 1 + r6040
        series_sw.append((dates[i], idx_sw)); series_st.append((dates[i], idx_st))
        series_spy.append((dates[i], S[i] / S[260] * 100))
    sw_st, st_st = stats(series_sw), stats(series_st)
    sw_st["weekly"] = weekly(series_sw)
    st_st["weekly"] = weekly(series_st)
    labels = {"R1": "Risk-On", "R2": "Risk-Off", "R3": "Crisis"}
    ma_last = sum(S[-200:]) / 200
    return dict(switched=sw_st, static=st_st, spy=stats(series_spy), current_regime=regime[-1] if regime else None,
                spy_vs_ma=(S[-1] / ma_last - 1) * 100, vol_pct=(pct * 100),
                current_label=labels.get(regime[-1], "") if regime else "",
                last_date=dates[-1], rule="R1: SPY>200d MA and vol<85th pct | R2: SPY<200d MA | R3: 20d vol >85th pct (2y window); exposure 1.0/0.5/0.2 on 60/40, rest SHV")

def build_paper(sleeves):
    """sleeves: list of (name, alloc_usd, daily_series)"""
    maps = []
    for nm, alloc, ser in sleeves:
        d = dict(ser or [])
        ks = sorted(d)
        prev = [k for k in ks if k <= PAPER_START]
        base = d[prev[-1]] if prev else None
        maps.append((nm, alloc, d, base))
    all_d = sorted(set().union(*[set(m[2]) for m in maps])) if maps else []
    all_d = [d for d in all_d if d >= PAPER_START]
    rows = []
    for d in all_d:
        pnls = {}
        tot = 0.0
        for nm, alloc, m, base in maps:
            if base is None or d not in m:
                p = 0.0
            else:
                p = alloc * (m[d] / base - 1)
            pnls[nm] = round(p, 2)
            tot += p
        rows.append({"date": d, "pnl": round(tot, 2), "equity": round(PAPER_CAP + tot, 2), "sleeves": pnls})
    return {"start": PAPER_START, "capital": PAPER_CAP, "rows": rows,
            "allocations": {nm: alloc for nm, alloc, _, _ in maps}}

def crypto_regime(cpx):
    rows = cpx["BTC"]["rows"]
    dates = [d for d, _ in rows]
    C = [v for _, v in rows]
    rC = [0.0] + [C[i] / C[i - 1] - 1 for i in range(1, len(C))]
    regime = []
    cur = "R1"
    idx_sw = idx_st = 100.0
    series_sw, series_st = [], []
    for i in range(len(dates)):
        if i < 200:
            regime.append(None)
            if i >= 1:
                idx_st *= 1 + rC[i]
                idx_sw *= 1 + rC[i]
                series_sw.append((dates[i], idx_sw)); series_st.append((dates[i], idx_st))
            continue
        ma = sum(C[i - 200:i]) / 200
        rets = [C[j] / C[j - 1] - 1 for j in range(i - 20, i)]
        m = sum(rets) / 20
        sd = (sum((x - m) ** 2 for x in rets) / 20) ** 0.5 * (252 ** 0.5)
        hist = []
        for k in range(max(20, i - 365), i, 5):
            rr = [C[j] / C[j - 1] - 1 for j in range(k - 20, k)]
            mm = sum(rr) / 20
            hist.append((sum((x - mm) ** 2 for x in rr) / 20) ** 0.5 * (252 ** 0.5))
        pct = sum(1 for h in hist if h < sd) / len(hist) if hist else 0.5
        if pct > 0.85:
            cur = "R3"
        elif C[i] < ma:
            cur = "R2"
        else:
            cur = "R1"
        regime.append(cur)
        e = {"R1": 1.0, "R2": 0.5, "R3": 0.2}[cur]
        idx_sw *= 1 + (e * rC[i])
        idx_st *= 1 + rC[i]
        series_sw.append((dates[i], idx_sw)); series_st.append((dates[i], idx_st))
    labels = {"R1": "Risk-On", "R2": "Risk-Off", "R3": "Crisis"}
    sw_st, st_st = stats(series_sw), stats(series_st)
    sw_st["weekly"] = weekly(series_sw)
    st_st["weekly"] = weekly(series_st)
    ma_last = sum(C[-200:]) / 200
    return dict(switched=sw_st, static=st_st, current_regime=regime[-1] if regime else None,
                btc_vs_ma=(C[-1] / ma_last - 1) * 100, vol_pct=(pct * 100),
                current_label=labels.get(regime[-1], "") if regime else "",
                last_date=dates[-1], rule="Crypto: R1 BTC>200d MA and vol<85th pct | R2 BTC<200d MA | R3 20d vol >85th pct (1y window); exposure 1.0/0.5/0.2 on BTC, rest cash")

def main():
    px = get_prices()
    cpx = get_crypto()
    fund = get_funding()
    out = {"generated": TODAY}
    s1 = s1_carry(cpx["BTC"]["rows"], fund.get("BTC", []))
    if s1: out["s1_carry"] = s1
    s1e = s1_carry(cpx["ETH"]["rows"], fund.get("ETH", []))
    if s1e: out["s1_carry_eth"] = s1e
    pairs = {}
    for a, bb in (("AVGO", "NVDA"), ("TSM", "NVDA"), ("MSI", "NVDA")):
        st = pair_bt(a, bb, px)
        if st: pairs[a + "/" + bb] = st
    out["s2_pairs"] = pairs
    s4 = s4_beta_match(px)
    if s4: out["s4_smh_qqq"] = s4
    s3 = s3_quality(px)
    if s3: out["s3_quality_neutral"] = s3
    cp = pair_bt("ETH", "BTC", cpx)
    if cp: out["crypto_pair_eth_btc"] = cp
    s5 = factor_lowvol_mom(px, UNIVERSE)
    if s5: out["s5_lowvol_mom"] = s5
    out["regime"] = regime_backtest(px)
    out["crypto_regime"] = crypto_regime(cpx)
    DIR.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))

    sleeves = []
    if s1: sleeves.append(("S1 BTC carry", SLEEVE_CAP, s1.get("daily", [])))
    if s1e: sleeves.append(("S1 ETH carry", SLEEVE_CAP, s1e.get("daily", [])))
    if "MSI/NVDA" in pairs: sleeves.append(("S2 MSI/NVDA pair", SLEEVE_CAP, pairs["MSI/NVDA"].get("daily", [])))
    if s3: sleeves.append(("S3 quality neutral", SLEEVE_CAP, s3.get("daily", [])))
    if s4: sleeves.append(("S4 SMH/QQQ beta", SLEEVE_CAP, s4.get("daily", [])))
    if cp: sleeves.append(("Crypto ETH/BTC pair", SLEEVE_CAP, cp.get("daily", [])))
    if s5: sleeves.append(("S5 lowvol+mom equity", SLEEVE_CAP, s5.get("daily", [])))
    paper = build_paper(sleeves)
    PAPER.write_text(json.dumps(paper, indent=1))

    print("S1 BTC carry", round(s1["total"], 1) if s1 else None, "avg ann %.2f%%" % s1["avg_annual"] if s1 else "")
    print("S1 ETH carry", round(s1e["total"], 1) if s1e else None, "avg ann %.2f%%" % s1e["avg_annual"] if s1e else "")
    for k, v in pairs.items():
        print("S2", k, round(v["total"], 1), "sharpe %.2f" % v["sharpe"], "trades", v["trades"])
    if s4: print("S4 SMH/QQQ", round(s4["total"], 1), "sharpe %.2f" % s4["sharpe"])
    if s3: print("S3 quality neutral", round(s3["total"], 1), "sharpe %.2f" % s3["sharpe"])
    if cp: print("Crypto ETH/BTC pair", round(cp["total"], 1), "sharpe %.2f" % cp["sharpe"], "trades", cp["trades"])
    if s5: print("S5 lowvol+momentum", round(s5["total"], 1), "sharpe %.2f" % s5["sharpe"])
    rg = out["regime"]
    crg = out["crypto_regime"]
    print("Crypto regime", crg["current_regime"], crg["current_label"], "switched %.1f%% static %.1f%%" % (crg["switched"]["total"], crg["static"]["total"]))
    print("Regime", rg["current_regime"], rg["current_label"], "switched %.1f%% static %.1f%%" % (rg["switched"]["total"], rg["static"]["total"]))
    print("paper rows", len(paper["rows"]), paper["rows"][-1] if paper["rows"] else "")

main()
