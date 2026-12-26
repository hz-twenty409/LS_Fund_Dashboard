#!/usr/bin/env python3
"""paper_pnl_dashboard.py - static HTML dashboard of paper-trading PnL.

Groups:
  EQUITY : SPY 0DTE premium paper, Theme paper (weekly/daily), Long/short desk anchors backtest
  CRYPTO : CryptoTrade paper book, Meteora DLMM LP
Benchmarks: SPY, QQQ (Yahoo), BTC, SOL (CoinGecko), cached daily.
Output: vault Reports/paper-pnl.html (+ .json), workspace copy paper-pnl.html.
"""
import json, datetime, html, pathlib, urllib.request, bisect
import dashboard_markets as DMK

TZ = datetime.timezone(datetime.timedelta(hours=8))
NOW = datetime.datetime.now(TZ).strftime("%Y-%m-%d %H:%M SGT")
TODAY = datetime.datetime.now(TZ).date().isoformat()
VAULT = pathlib.Path("/home/hanzhong/obsidian-orphancrawl/OrphanCrawl_openclaw")
WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
CRYPTO = VAULT / "Memory/CryptoTrade/portfolio_state.json"
ZDTE = pathlib.Path("/home/hanzhong/spy0dte/cache/paper.json")
METEORA = WS / "strategies/meteora-dlmm/pnl_state.json"
THEME_DIR = WS / "memory/theme_paper"
THEME_CFG = THEME_DIR / "config.json"
THEME_LEDGER = THEME_DIR / "ledger.jsonl"
ANCHORS = WS / "memory/desk_anchors/backtest.json"
ANCHORS_PAPER = WS / "memory/desk_anchors/paper.json"
DESK_LS = WS / "memory/desk_ls/paper.json"
NEUTRAL = WS / "memory/neutral/backtest.json"
NEUTRAL_PAPER = WS / "memory/neutral/paper.json"
NEWS = WS / "memory/news/positions_news.json"
MD_CACHE = WS / "memory/market/markets_data.json"
MD_ANCHOR_PRICES = WS / "memory/desk_anchors/prices.json"
OUT = VAULT / "Reports/paper-pnl.html"
BENCH_CACHE = WS / "memory/market/paper_benchmarks.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

ROYAL = "#4169e1"
MAROON = "#800020"
SPY_C = "#64748b"
QQQ_C = "#7c3aed"
BTC_C = "#d97706"
SOL_C = "#0f766e"

def load(p):
    try:
        return json.loads(pathlib.Path(p).read_text())
    except Exception as e:
        print("WARN load", p, e)
        return {}

def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())

def get_benchmarks():
    cache = load(BENCH_CACHE)
    ok = cache.get("fetched") == TODAY and all(k in cache and len(cache[k]) > 20 for k in ("spy", "qqq", "smh", "btc", "sol", "vix"))
    if ok:
        return cache
    out = dict(cache)
    try:
        for sym, symu in (("spy", "SPY"), ("qqq", "QQQ"), ("smh", "SMH"), ("vix", "^VIX")):
            j = fetch_json("https://query2.finance.yahoo.com/v8/finance/chart/" + symu + "?range=1y&interval=1d")
            r = j["chart"]["result"][0]
            ts = r["timestamp"]
            cl = r["indicators"]["quote"][0]["close"]
            out[sym] = [[datetime.datetime.fromtimestamp(t, tz=TZ).date().isoformat(), c] for t, c in zip(ts, cl) if c is not None]
        for sym, cid, bsym in (("btc", "bitcoin", "BTCUSDT"), ("sol", "solana", "SOLUSDT")):
            try:
                j = fetch_json("https://api.coingecko.com/api/v3/coins/" + cid + "/market_chart?vs_currency=usd&days=365&interval=daily")
                out[sym] = [[datetime.datetime.fromtimestamp(p[0] / 1000, tz=TZ).date().isoformat(), p[1]] for p in j["prices"]]
            except Exception as e1:
                try:
                    kl = fetch_json("https://api.binance.com/api/v3/klines?symbol=" + bsym + "&interval=1d&limit=365")
                    out[sym] = [[datetime.datetime.fromtimestamp(k[0] / 1000, tz=TZ).date().isoformat(), float(k[4])] for k in kl]
                    print("benchmark backup (binance)", sym)
                except Exception as e2:
                    print("WARN benchmark crypto", sym, str(e1)[:60], str(e2)[:60])
        out["fetched"] = TODAY
        BENCH_CACHE.parent.mkdir(parents=True, exist_ok=True)
        BENCH_CACHE.write_text(json.dumps(out))
        print("benchmarks refreshed", TODAY)
    except Exception as e:
        print("WARN benchmark fetch failed, using cache:", e)
    return out

SENT_CACHE = WS / "memory/market/paper_sentiment.json"


def get_sentiment():
    """Fear & Greed (CNN equities, alternative.me crypto) — cached daily. Never fails the page."""
    cache = load(SENT_CACHE) or {}
    if cache.get("fetched") == TODAY and cache.get("equity"):
        return cache
    out = dict(cache)
    headers = {"User-Agent": UA, "Accept": "*/*",
               "Referer": "https://www.cnn.com/markets/fear-and-greed", "Origin": "https://www.cnn.com"}
    try:
        req = urllib.request.Request("https://production.dataviz.cnn.io/index/fearandgreed/graphdata", headers=headers)
        j = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
        fg = j.get("fear_and_greed") or {}
        out["equity"] = {"score": round(float(fg.get("score") or 0), 1), "rating": fg.get("rating") or "",
                         "date": str(fg.get("timestamp") or "")[:10]}
    except Exception as e:
        print("WARN equity fear&greed failed:", e)
    try:
        j = fetch_json("https://api.alternative.me/fng/?limit=1")
        d = ((j.get("data") or [{}])[0])
        out["crypto"] = {"score": int(d.get("value") or 0), "rating": d.get("value_classification") or ""}
    except Exception as e:
        print("WARN crypto fear&greed failed:", e)
    out["fetched"] = TODAY
    try:
        SENT_CACHE.parent.mkdir(parents=True, exist_ok=True)
        SENT_CACHE.write_text(json.dumps(out))
    except Exception:
        pass
    return out


def b_at(b, d):
    ks = [x[0] for x in b]
    m = {x[0]: x[1] for x in b}
    i = bisect.bisect_right(ks, d) - 1
    return m[ks[i]] if i >= 0 else None

def norm_bench(b, start_iso, dates):
    base = b_at(b, start_iso)
    if not base:
        return []
    return [(d, (b_at(b, d) / base - 1) * 100) for d in dates if b_at(b, d) is not None]

def abs_from_pct(pts, base):
    return [(d, base * (1 + v / 100.0)) for d, v in pts]

def bench_abs(b, start_iso, dates, base):
    return abs_from_pct(norm_bench(b, start_iso, dates), base)

def pair_charts(pcts, abss, base):
    lab = 'Absolute $ (start ' + format(base, ',.0f') + ') vs same-capital benchmarks'
    return ('<div class="chartlabel">PnL % vs benchmarks</div>' + svg_lines(pcts)
            + '<div class="chartlabel">' + lab + '</div>' + svg_lines(abss, fmt="abs"))

def brief(what, steps, horizon=""):
    li = ''.join('<li>' + html.escape(x) + '</li>' for x in steps)
    hz = ('<div class="horizon"><span class="hzlabel">Time horizon</span> ' + html.escape(horizon) + '</div>') if horizon else ''
    return ('<div class="brief"><div class="what"><b>What it is:</b> ' + html.escape(what) + '</div>'
            + hz + '<ol>' + li + '</ol></div>')

# ---------- books ----------
def rows_crypto():
    d = load(CRYPTO)
    eh = d.get("equity_history") or []
    closed = d.get("closed") or []
    byday = {}
    for c in closed:
        day = c.get("closed_on") or ((c.get("events") or [{}])[0].get("ts", "")[:10])
        if day:
            byday.setdefault(day, []).append(c)
    rows, prev = [], d.get("base_equity_usd", 10000.0)
    for e in eh:
        eq = e.get("equity")
        pnl = (eq - prev) if eq is not None else None
        rows.append(dict(date=e["date"], pnl=pnl, pnl_pct=(pnl / prev * 100 if pnl is not None and prev else None),
                         equity=eq, realized=e.get("realized"), unreal=e.get("unreal"),
                         open=e.get("open"), closed=byday.get(e["date"], [])))
        if eq is not None:
            prev = eq
    rows.sort(key=lambda r: r["date"], reverse=True)
    meta = dict(name="Crypto", long="CryptoTrade paper book", equity=eh[-1]["equity"] if eh else None,
                base=d.get("base_equity_usd", 10000.0), n=len(eh),
                last=eh[-1]["date"] if eh else None, first=eh[0]["date"] if eh else None, accent=MAROON)
    return meta, rows

def rows_0dte():
    d = load(ZDTE)
    trades = d.get("trades") or []
    byday = {}
    for t in trades:
        byday.setdefault(t["date"], []).append(t)
    rows = []
    for day in sorted(byday, reverse=True):
        ts = byday[day]
        pnl = sum(t.get("pnl_usd", 0) for t in ts)
        eq = ts[-1].get("equity_after")
        before = (eq - pnl) if eq is not None else None
        rows.append(dict(date=day, pnl=pnl, pnl_pct=(pnl / before * 100 if before else None), equity=eq, trades=ts))
    meta = dict(name="SPY 0DTE", long="SPY 0DTE premium paper book", equity=d.get("equity"),
                base=d.get("start_capital", 10000.0), n=len(byday),
                last=max(byday) if byday else None, first=min(byday) if byday else None, accent=ROYAL)
    return meta, rows

def rows_meteora():
    d = load(METEORA)
    weeks = [w for w in (d.get("weeks") or []) if w.get("net_usd") is not None and w.get("nav_close") is not None]
    seen = set()
    rows, prev = [], d.get("capital_paper_usd", 10000.0)
    for w in weeks:
        if w.get("date") in seen:
            continue
        seen.add(w.get("date"))
        net, nav = w.get("net_usd"), w.get("nav_close")
        rows.append(dict(date=w.get("date"), label=w.get("label"), pnl=net,
                         pnl_pct=(net / prev * 100 if prev else None), equity=nav,
                         fees=w.get("fees_usd"), div=w.get("divergence"), nav=nav))
        if nav:
            prev = nav
    rows.sort(key=lambda r: r["date"] or "", reverse=True)
    meta = dict(name="Meteora DLMM", long="Meteora DLMM LP weekly paper", equity=rows[0]["nav"] if rows else None,
                base=d.get("capital_paper_usd", 10000.0), n=len(rows),
                last=rows[0]["date"] if rows else None, first=rows[-1]["date"] if rows else None, accent=MAROON)
    return meta, rows

def load_theme():
    """Theme paper: config + optional daily ledger rows."""
    cfg = load(THEME_CFG)
    rows = []
    if THEME_LEDGER.exists():
        for line in THEME_LEDGER.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("date") and r.get("eq_hedged") is not None:
                rows.append(r)
    rows.sort(key=lambda r: r["date"])
    meta = dict(name="Theme paper", long="Thematic AI/semi long-short (paper)",
                equity=rows[-1]["eq_hedged"] if rows else None,
                base=cfg.get("capital", 100000.0), n=len(rows),
                last=rows[-1]["date"] if rows else None,
                first=rows[0]["date"] if rows else None,
                start_date=cfg.get("start_date"), accent=ROYAL,
                cfg=cfg)
    return meta, rows

def load_anchors():
    d = load(ANCHORS)
    if not d:
        return None
    return d

def step_daily(points, end_date=None):
    if not points:
        return []
    pts = sorted(points)
    out = []
    start = datetime.date.fromisoformat(pts[0][0])
    end = max(datetime.date.fromisoformat(end_date or TODAY), datetime.date.fromisoformat(pts[-1][0]))
    cur, idx, d = pts[0][1], 0, start
    while d <= end:
        while idx < len(pts) and pts[idx][0] <= d.isoformat():
            cur = pts[idx][1]
            idx += 1
        out.append((d.isoformat(), cur))
        d += datetime.timedelta(days=1)
    return out

def pct_series(eq_pts, base=None):
    if not eq_pts:
        return []
    b = base or eq_pts[0][1]
    return [(d, (v / b - 1) * 100) for d, v in eq_pts]

def combine_books(series_list):
    """series_list: list of [(date, value)] ascending. Returns daily summed series from common start."""
    series_list = [s for s in series_list if s]
    if not series_list:
        return []
    start = max(s[0][0] for s in series_list)
    end = max(s[-1][0] for s in series_list)
    maps = [dict(s) for s in series_list]
    keys = [sorted(m) for m in maps]
    d0 = datetime.date.fromisoformat(start)
    d1 = datetime.date.fromisoformat(end)
    out = []
    d = d0
    while d <= d1:
        iso = d.isoformat()
        vals = []
        for m, ks in zip(maps, keys):
            i = bisect.bisect_right(ks, iso) - 1
            if i < 0:
                vals = None
                break
            vals.append(m[ks[i]])
        if vals:
            out.append((iso, sum(vals)))
        d += datetime.timedelta(days=1)
    return out

# ---------- stats ----------
def stats(eq_pts):
    pts = sorted(eq_pts)
    if len(pts) < 2:
        return {}
    vals = [v for _, v in pts]
    base = vals[0]
    tot = (vals[-1] / base - 1) * 100
    peak, mdd = vals[0], 0.0
    for v in vals:
        peak = max(peak, v)
        mdd = min(mdd, (v / peak - 1) * 100)
    rets = [(vals[i] / vals[i - 1] - 1) * 100 for i in range(1, len(vals)) if vals[i - 1]]
    wins = sum(1 for r in rets if r > 0)
    return dict(total=tot, mdd=mdd, best=max(rets) if rets else 0, worst=min(rets) if rets else 0,
                win=(100 * wins / len(rets)) if rets else 0, n=len(pts), base=base, last=vals[-1])

D = chr(36)
def money(x):
    if x is None:
        return "—"
    s = "+" if x > 0 else ("−" if x < 0 else "")
    return s + D + format(abs(x), ",.2f")

def money0(x):
    if x is None:
        return "—"
    return D + format(x, ",.2f")

def pct(x, d=2):
    if x is None:
        return "—"
    s = "+" if x > 0 else ("−" if x < 0 else "")
    return s + format(abs(x), ".%df" % d) + "%"

def cls(x):
    return "pos" if x and x > 0 else ("neg" if x and x < 0 else "flat")

# ---------- svg ----------
def svg_lines(series, height=300, width=940, pad_r=142, fmt="pct"):
    pts_all = [(d, v) for s in series for d, v in s["pts"] if v is not None]
    if not pts_all:
        return '<div class="empty">no data yet</div>'
    dates = sorted(set(d for d, _ in pts_all))
    vals = [v for _, v in pts_all]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    lo -= span * 0.12
    hi += span * 0.12
    W, H = width, height
    L, R, T, B = (80 if fmt == "abs" else 62), pad_r, 16, 28
    def FMT(v, d=1):
        return pct(v, d) if fmt == "pct" else money0(v)
    pw, ph = W - L - R, H - T - B
    o0 = datetime.date.fromisoformat(dates[0]).toordinal()
    o1 = datetime.date.fromisoformat(dates[-1]).toordinal()
    ospan = (o1 - o0) or 1
    def X(iso):
        return L + (datetime.date.fromisoformat(iso).toordinal() - o0) / ospan * pw
    def Y(v):
        return T + (hi - v) / (hi - lo) * ph
    out = ['<svg viewBox="0 0 %d %d" class="chart" preserveAspectRatio="xMidYMid meet" role="img">' % (W, H)]
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        y = Y(v)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="grid"/>' % (L, y, W - R, y))
        out.append('<text x="%d" y="%.1f" class="ax" text-anchor="end">%s</text>' % (L - 8, y + 4, FMT(v, 1)))
    if lo < 0 < hi:
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="zero"/>' % (L, Y(0), W - R, Y(0)))
    nt = 6
    for i in range(nt):
        o = o0 + ospan * i / (nt - 1)
        iso = datetime.date.fromordinal(int(round(o))).isoformat()
        x = X(iso)
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" class="tick"/>' % (x, T, x, H - B))
        out.append('<text x="%.1f" y="%d" class="ax" text-anchor="middle">%s</text>' % (x, H - 8, datetime.date.fromisoformat(iso).strftime("%d %b")))
    def _pline(points, color, w, dash, op):
        pts = " ".join("%.1f,%.1f" % (X(d), Y(v)) for d, v in points)
        out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="%s"%s stroke-linejoin="round" stroke-linecap="round"%s/>' %
                   (pts, color, w, dash, (' stroke-opacity="%s"' % op) if op else ""))
    pfs = [s.get("paper_from") for s in series if s.get("paper_from")]
    paper_all = None
    if pfs:
        paper_all = min(pfs)
        if dates[0] < paper_all <= dates[-1]:
            xp = X(paper_all)
            out.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" fill="#f59e0b" opacity="0.14"/>' % (xp, T, max(0.0, W - R - xp), ph))
            out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#f59e0b" stroke-width="2" stroke-dasharray="5 3"/>' % (xp, T, xp, H - B))
            out.append('<text x="%.1f" y="%d" class="ax" text-anchor="end" fill="#b45309">paper from %s &#9654;</text>' % (xp - 4, T + 11, paper_all))
    ends = []
    for s in series:
        p = [(d, v) for d, v in s["pts"] if v is not None]
        if not p:
            continue
        dash = ' stroke-dasharray="5 4"' if s.get("dash") else ""
        pf = s.get("paper_from")
        bt = [(d, v) for d, v in p if pf and d < pf]
        pp = [(d, v) for d, v in p if pf and d >= pf]
        if pf and bt and pp:
            _pline(bt, s["color"], s.get("w", 2.2), dash, 0.45)
            seg = [bt[-1]] + pp
            _pline(seg, "#f59e0b", 3.2, "", None)
            out.append('<circle cx="%.1f" cy="%.1f" r="3.4" fill="#f59e0b" stroke="#fff" stroke-width="1.2"><title>paper starts %s</title></circle>' % (X(pf), Y(bt[-1][1]), paper_all or pf))
            out.append('<circle cx="%.1f" cy="%.1f" r="4.4" fill="#f59e0b" stroke="#fff" stroke-width="1.2"/>' % (X(pp[-1][0]), Y(pp[-1][1])))
            endcol = "#f59e0b"
        else:
            _pline(p, s["color"], s.get("w", 2.2), dash, None)
            lx, ly = X(p[-1][0]), Y(p[-1][1])
            out.append('<circle cx="%.1f" cy="%.1f" r="3.2" fill="%s"/>' % (lx, ly, s["color"]))
            endcol = s["color"]
        lx, ly = X(p[-1][0]), Y(p[-1][1])
        if s.get("label", True):
            ends.append([ly, endcol, html.escape(s["name"]) + " " + FMT(p[-1][1], 1) + (" (paper)" if (pf and bt and pp) else "")])
        for d, v in p[::max(1, len(p) // 40)]:
            out.append('<circle cx="%.1f" cy="%.1f" r="4" fill="transparent"><title>%s %s: %s</title></circle>' % (X(d), Y(v), html.escape(s["name"]), d, FMT(v, 2)))
    ends.sort(key=lambda e: e[0])
    for i in range(1, len(ends)):
        if ends[i][0] - ends[i - 1][0] < 14:
            ends[i][0] = ends[i - 1][0] + 14
    if ends and ends[-1][0] > H - B:
        shift = ends[-1][0] - (H - B)
        for e in ends:
            e[0] -= shift
    for ly, col, txt in ends:
        out.append('<text x="%.1f" y="%.1f" class="lbl" fill="%s">%s</text>' % (W - R + 8, max(T + 8, ly + 4), col, txt))
    out.append('</svg>')
    return "".join(out)

def svg_bars(pts, height=170, width=940):
    pts = sorted(pts)
    if not pts:
        return '<div class="empty">no data yet</div>'
    vals = [v for _, v in pts]
    lo, hi = min(0, min(vals)), max(0, max(vals))
    sp = (hi - lo) or 1
    lo -= sp * 0.1
    hi += sp * 0.1
    W, H = width, height
    L, R, T, B = 62, 14, 10, 24
    pw, ph = W - L - R, H - T - B
    o0 = datetime.date.fromisoformat(pts[0][0]).toordinal()
    o1 = datetime.date.fromisoformat(pts[-1][0]).toordinal()
    ospan = (o1 - o0) or 1
    def Y(v):
        return T + (hi - v) / (hi - lo) * ph
    out = ['<svg viewBox="0 0 %d %d" class="chart" preserveAspectRatio="xMidYMid meet">' % (W, H)]
    for i in range(3):
        v = lo + (hi - lo) * i / 2
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="grid"/>' % (L, Y(v), W - R, Y(v)))
        out.append('<text x="%d" y="%.1f" class="ax" text-anchor="end">%s</text>' % (L - 8, Y(v) + 4, money(v)))
    y0 = Y(0)
    bw = max(1.5, pw / max(len(pts), 1) * 0.62)
    for d, v in pts:
        x = L + (datetime.date.fromisoformat(d).toordinal() - o0) / ospan * pw
        y = Y(v)
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="1"><title>%s %s</title></rect>' %
                   (x - bw / 2, min(top if False else min(y, y0), y0), bw, max(abs(y0 - y), 1), "#16a34a" if v >= 0 else "#dc2626", d, money(v)))
    out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="zero"/>' % (L, y0, W - R, y0))
    nt = 6
    for i in range(nt):
        o = o0 + ospan * i / (nt - 1)
        iso = datetime.date.fromordinal(int(round(o))).isoformat()
        x = L + (o - o0) / ospan * pw
        out.append('<text x="%.1f" y="%d" class="ax" text-anchor="middle">%s</text>' % (x, H - 6, datetime.date.fromisoformat(iso).strftime("%d %b")))
    out.append('</svg>')
    return "".join(out)

def freshness_card():
    """When each data feed and each paper book last ran (file mtime + payload timestamp)."""
    def mtime(p):
        try:
            return datetime.datetime.fromtimestamp(p.stat().st_mtime, TZ)
        except Exception:
            return None

    def fmt(dt):
        return dt.strftime("%Y-%m-%d %H:%M") if dt else "—"

    def ago(dt):
        if not dt:
            return "—"
        s = (datetime.datetime.now(TZ) - dt).total_seconds()
        if s < 3600:
            return "%d min" % max(1, int(s // 60))
        if s < 86400:
            return "%.1f h" % (s / 3600.0)
        return "%d d" % int(s // 86400)

    def parse_iso(v):
        try:
            t = datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=TZ)
            return t.astimezone(TZ)
        except Exception:
            return None

    def parse_any(v):
        t = parse_iso(v)
        if t:
            return t
        try:
            return datetime.datetime.strptime(str(v).replace(" SGT", ""), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
        except Exception:
            return None

    rows = []

    def add(name, kind, run_dt, detail):
        rows.append('<tr><td>' + html.escape(name) + '</td><td class="note">' + kind + '</td><td>' + fmt(run_dt) +
                    ' SGT</td><td class="num">' + ago(run_dt) + '</td><td class="note">' + html.escape(detail) + '</td></tr>')

    iq = load(WS / "memory/market/intraday.json") or {}
    add("Live quotes", "feed pull", parse_iso(iq.get("ts")),
        str(len(iq.get("quotes") or {})) + " symbols · " + str(iq.get("source") or "Yahoo/Binance/Stooq"))
    op = load(WS / "memory/market/spy_options.json") or {}
    add("SPY option chain", "feed pull", parse_iso(op.get("fetched")),
        "chain " + str(op.get("chain_as_of") or "—") + " · CBOE " + str(op.get("cboe_ts") or "—") + " UTC")
    nw = load(NEWS) or {}
    add("News headlines", "feed pull", parse_any(nw.get("fetched")), str(len(nw.get("items") or [])) + " items")
    bmc = load(BENCH_CACHE) or {}
    add("Benchmarks SPY/QQQ/BTC/SOL", "feed pull", mtime(BENCH_CACHE), "payload date " + str(bmc.get("fetched") or "—"))
    mdc = load(MD_CACHE) or {}
    add("Markets & macro data", "feed pull", mtime(MD_CACHE), "payload date " + str(mdc.get("fetched") or "—"))

    z = load(ZDTE) or {}
    zt = z.get("trades") or []
    _zr = [mtime(p) for p in pathlib.Path("/home/hanzhong/spy0dte/cache").glob("shadow_log.jsonl")]
    _zr += [mtime(p) for p in pathlib.Path("/home/hanzhong/spy0dte/cache").glob("session_guard_*")]
    _zr = [x for x in _zr if x] + [mtime(ZDTE)]
    add("SPY 0DTE paper", "paper run", max([x for x in _zr if x]) if any(_zr) else None,
        "bot last evaluated · marks to " + str(zt[-1].get("date") if zt else "—") + " · " + str(len(zt)) + " trades")
    cz = load(CRYPTO) or {}
    ce = cz.get("equity_history") or []
    add("CryptoTrade paper", "paper run", mtime(CRYPTO), "last sync " + str(cz.get("last_sync") or "—") + " · marks to " + str(ce[-1].get("date") if ce else "—"))
    me = load(METEORA) or {}
    mw = [w for w in (me.get("weeks") or []) if w.get("date")]
    add("Meteora DLMM paper", "paper run", mtime(METEORA), "weeks to " + str(mw[-1].get("date") if mw else "—"))
    th = load_theme()[1]
    add("Theme paper", "paper run", mtime(THEME_LEDGER), "marks to " + str(th[-1].get("date") if th else "—"))
    np_ = load(NEUTRAL_PAPER) or {}
    npr = np_.get("rows") or []
    add("Neutral sleeves paper", "paper run", mtime(NEUTRAL_PAPER), "marks to " + str(npr[-1].get("date") if npr else "—") + " · " + str(len(npr)) + " marks")
    dls = load(DESK_LS) or {}
    add("Desk L/S paper", "paper run", mtime(DESK_LS), "generated " + str(dls.get("generated") or "—"))
    anp = load(ANCHORS_PAPER) or {}
    anr = [r.get("date") for a in (anp.get("anchors") or {}).values() for r in (a.get("rows") or []) if r.get("date")]
    add("Desk anchors paper", "paper run", mtime(ANCHORS_PAPER), "marks to " + (max(anr) if anr else "—") + " · " + str(len(anr)) + " anchor-marks")
    for lbl, fp in (("2027 equity sleeves paper", WS / "memory/outlook_2027/paper_equity.json"),
                    ("2027 crypto sleeves paper", WS / "memory/outlook_2027/paper_crypto.json")):
        d = load(fp) or {}
        ds = [r[0] for s in (d.get("sleeves") or {}).values() for r in (s.get("rows") or []) if r and r[0]]
        add(lbl, "paper run", mtime(fp), "marks to " + (max(ds) if ds else "—"))

    return ('<div class="card sub"><h2>Data freshness &mdash; when each feed pull and paper run last happened</h2>'
            '<p class="desc">Last run = when the local cache was rewritten (SGT); Detail carries the payload own timestamp. '
            'Feeds refresh every 15 min (quotes, news) or hourly (SPY chain); paper books mark once per daily close.</p>'
            '<div class="tablewrap"><table><thead><tr><th>Source</th><th>Kind</th><th>Last run</th><th class="num">Age</th><th>Detail</th></tr></thead><tbody>'
            + "".join(rows) + '</tbody></table></div></div>')


# ---------- html bits ----------
def chip(k, v, c=""):
    return '<div class="chip"><div class="ck">' + html.escape(k) + '</div><div class="cv ' + c + '">' + html.escape(v) + '</div></div>'

def stat_chips(st, bench_txt):
    base = st.get("base") or 0
    pl = (st.get("last") - base) if base else 0
    pl_txt = (("+" if pl >= 0 else "-") + D + format(abs(pl), ",.0f")) if base else "—"
    cap_txt = (D + format(base, ",.0f")) if base else "—"
    return ('<div class="chips">' + chip("Total return", pct(st.get("total")), cls(st.get("total")))
            + chip("P&L", pl_txt, cls(pl)) + chip("Capital", cap_txt)
            + chip("Max drawdown", pct(st.get("mdd")), "neg" if st.get("mdd") else "")
            + chip("Best day", pct(st.get("best")), cls(st.get("best")))
            + chip("Worst day", pct(st.get("worst")), cls(st.get("worst")))
            + chip("Up days", format(st.get("win", 0), ".0f") + "%")
            + chip("Marks", str(st.get("n", 0)))
            + chip("Benchmark", bench_txt) + '</div>')

def tile(meta, st, sub_txt, accent):
    eq = meta.get("equity")
    eqs = money0(eq) if eq is not None else "—"
    return ('<div class="tile" style="border-top:3px solid ' + accent + '"><div class="tname">' + html.escape(meta["name"]) + '</div>'
            '<div class="tval">' + eqs + '</div>'
            '<div class="trow"><span class="' + cls(st.get("total")) + '">' + pct(st.get("total")) + '</span>'
            '<span class="tmuted">vs ' + D + format(meta.get("base") or 0, ",.0f") + ' start</span></div>'
            '<div class="trow tmuted">' + html.escape(sub_txt) + '</div></div>')

def group_tile(name, equity, base, ret, sub, accent):
    return ('<div class="tile grp" style="border-top:3px solid ' + accent + '"><div class="tname">' + html.escape(name) + '</div>'
            '<div class="tval">' + money0(equity) + '</div>'
            '<div class="trow"><span class="' + cls(ret) + '">' + pct(ret) + '</span>'
            '<span class="tmuted">vs ' + D + format(base, ",.0f") + ' start</span></div>'
            '<div class="trow tmuted">' + html.escape(sub) + '</div></div>')

FUNDING_CARRY = WS / "memory" / "crypto" / "funding_carry.json"


def _fm(v):
    v = float(v or 0)
    if v >= 1e9:
        return format(v / 1e9, ".2f") + "B"
    if v >= 1e6:
        return format(v / 1e6, ".0f") + "M"
    return money0(v)


def funding_carry_card():
    """Spot-long / perp-short funding carry card for the crypto tab."""
    d = load(FUNDING_CARRY) or {}
    rows = d.get("rows") or []
    if not rows:
        return ""
    best = rows[0]
    hype = next((r for r in rows if r.get("sym") == "HYPE"), best)
    qual = [r for r in rows if r.get("qualifies")]
    body = ""
    for r in rows:
        ok = r.get("qualifies")
        sig = '<span class="pos">CARRY</span>' if ok else '<span class="tmuted">below floor</span>'
        body += ('<tr><td><b>' + html.escape(r["sym"]) + '</b></td>'
                 '<td class="num">' + format(r.get("funding_1h", 0) * 100, ".4f") + '%</td>'
                 '<td class="num ' + cls(r.get("apr")) + '">' + format(r.get("apr", 0), ".1f") + '%</td>'
                 '<td class="num">' + (format(r["apr_21d"], ".1f") + '%' if r.get("apr_21d") is not None else "—") + '</td>'
                 '<td class="num">' + format(r.get("premium", 0) * 100, ".2f") + '%</td>'
                 '<td class="num">' + _fm(r.get("oi_usd")) + '</td>'
                 '<td class="num">' + _fm(r.get("vol24h_usd")) + '</td><td>' + sig + '</td></tr>')
    b = brief('delta-neutral crypto carry: buy the coin on spot, short the same notional on the perp, collect the funding the longs pay. $10k long spot + $10k short perp per sleeve.',
              ['Entry: funding >= ' + format(d.get("floor_apr", 8.0), ".0f") + '% annualised and the 21-day average also >= the floor; skip if the perp premium is above 0.5%.',
               'Exit: funding turns negative or the basis (perp premium) blows past 1%. Keep the short leg at 2x+ margin so a wick cannot liquidate it.',
               'Today: HYPE ' + format(hype.get("apr", 0), ".1f") + '% APR (' + (format(hype["apr_21d"], ".1f") + '% 21d avg' if hype.get("apr_21d") is not None else 'n/a') + '), best 21d = ' + html.escape(best["sym"]) + ' at ' + (format(best["apr_21d"], ".1f") + '%' if best.get("apr_21d") is not None else "n/a") + '.'],
              'days-weeks; review daily')
    return ('<div class="card" style="border-left:6px solid #12306b"><h2>Funding carry — long spot / short perp</h2>'
            + b +
            '<h3>Candidate screen (' + html.escape(str(d.get("source", "Hyperliquid perps"))) + ', ' + html.escape(str(d.get("as_of", ""))) + ')</h3>'
            '<div class="tablewrap"><table><thead><tr><th>Coin</th><th class="num">Funding 1h</th><th class="num">APR now</th>'
            '<th class="num">APR 21d</th><th class="num">Perp premium</th><th class="num">Open interest</th>'
            '<th class="num">24h volume</th><th>Signal</th></tr></thead><tbody>' + body + '</tbody></table></div>'
            '<div class="chips">' + chip('Carry names at floor', str(len(qual))) + chip('Best 21d carry', html.escape(best["sym"]) + ' ' + (format(best["apr_21d"], ".1f") + '%' if best.get("apr_21d") is not None else '—'))
            + chip('HYPE APR now', format(hype.get("apr", 0), ".1f") + '%', cls(hype.get("apr"))) + chip('HYPE perp premium', format(hype.get("premium", 0) * 100, ".2f") + '%') + '</div>'
            '<div class="note">Paper only. Funding is paid every hour by the perp longs to the shorts when positive; the short perp leg is delta-neutral against the spot long. '
            'Main risks: exchange/custody of the spot leg, liquidation on the short leg, funding flipping negative, and basis blowouts. Not investment advice.</div>'
            '<p class="desc">Starter size: $10,000 long HYPE spot + $10,000 short HYPE perp at ' + format(hype.get("mark", 0), ",.2f") + ' — expected carry '
            + format(hype.get("apr", 0), ".1f") + '% APR at today\'s rate (before fees, borrow and slippage).</p></div>')


def _legret(prices, sym, a, b):
    d = prices.get(sym)
    rows = d.get("rows") if isinstance(d, dict) else d
    pts = [(x[0], x[1]) for x in (rows or []) if a <= x[0] <= b]
    if len(pts) < 2:
        return None
    return (pts[-1][1] / pts[0][1] - 1) * 100


def outlook_data():
    """Merged 2027 backtest/paper data from the per-class worker files (fallback: combined)."""
    bt, pb = {"sleeves": {}}, {"sleeves": {}, "start": None}
    base = WS / "memory" / "outlook_2027"
    for c in ("equity", "crypto"):
        b = load(base / ("backtest_" + c + ".json")) or {}
        bt["sleeves"].update(b.get("sleeves") or {})
        q = load(base / ("paper_" + c + ".json")) or {}
        pb["sleeves"].update(q.get("sleeves") or {})
        pb["start"] = pb.get("start") or q.get("start")
    if not bt["sleeves"]:
        bt = load(base / "backtest.json") or {"sleeves": {}}
        pb = load(base / "paper.json") or {"sleeves": {}}
    return bt, pb


def _pl(stats_total_pct, alloc=10000.0):
    amt = alloc * (stats_total_pct or 0) / 100.0
    return amt


def outlook_stats_table(klass):
    bt, pb = outlook_data()
    sl = bt.get("sleeves") or {}
    rows = ""
    for name, v in sorted(sl.items(), key=lambda kv: (kv[1].get("key") or kv[0].split(" ")[0])):
        if v.get("class") != klass:
            continue
        s = v.get("stats") or {}
        tot = s.get("total_pct") or 0
        amt = _pl(tot)
        p = (pb.get("sleeves") or {}).get(name) or {}
        praw = p.get("rows") or []
        peq = praw[-1][2] if praw else None
        pamt = (peq - 10000.0) if peq is not None else None
        ppct = ((peq / 10000.0 - 1) * 100) if peq is not None else None
        rows += ('<tr><td>' + html.escape(name) + '</td>'
                 '<td class="num ' + cls(tot) + '">' + format(tot, "+.1f") + '%</td>'
                 '<td class="num ' + cls(amt) + '">' + ("+" if amt >= 0 else "-") + "$" + format(abs(amt), ",.0f") + '</td>'
                 '<td class="num">' + format(s.get("vol_pct") or 0, ".1f") + '%</td>'
                 '<td class="num neg">' + format(s.get("max_dd_pct") or 0, ".1f") + '%</td>'
                 '<td class="num">' + format(s.get("sharpe") or 0, "+.2f") + '</td>'
                 '<td class="num ' + cls(ppct) + '">' + (format(ppct, "+.2f") + '%' if ppct is not None else "&mdash;") + '</td>'
                 '<td class="num ' + cls(pamt) + '">' + (("+" if pamt >= 0 else "-") + "$" + format(abs(pamt), ",.2f") if pamt is not None else "&mdash;") + '</td></tr>')
    if not rows:
        return ""
    return ('<h3>Backtest &amp; paper book (every strategy allocated $10,000)</h3><div class="tablewrap"><table><thead><tr><th>Sleeve</th>'
            '<th class="num">Backtest %</th><th class="num">Backtest P&amp;L</th><th class="num">Vol</th><th class="num">Max DD</th>'
            '<th class="num">Sharpe</th><th class="num">Paper %</th><th class="num">Paper P&amp;L</th></tr></thead><tbody>'
            + rows + '</tbody></table></div>'
            '<div class="note">Backtest P&amp;L is on a $10,000 allocation over the test window; Paper P&amp;L is since the paper start (2026-12-21) and is $0.00 until the next close.</div>')


def outlook_sleeve_cards(klass):
    """One card per 2027 sleeve: P&L ($ and %), legs/instruments, backtest stats, chart."""
    bt, pb = outlook_data()
    out = []
    items = sorted((bt.get("sleeves") or {}).items(), key=lambda kv: (kv[1].get("key") or kv[0].split(" ")[0]))
    for name, v in items:
        if v.get("class") != klass:
            continue
        st_ = v.get("stats") or {}
        tot = st_.get("total_pct") or 0
        amt = _pl(tot)
        legs = v.get("legs") or []
        lr = ""
        for side, inst, wt, role in legs:
            lr += ('<tr><td style="cursor:pointer"><span class="' + ("neg" if side.lower().startswith("short") else "pos") + '">' + html.escape(side) + '</span></td>'
                   '<td><b>' + html.escape(inst) + '</b></td><td class="num">' + html.escape(wt) + '</td>'
                   '<td class="note">' + html.escape(role) + '</td></tr>')
        daily = v.get("daily") or []
        pts = [(d, round(val - 100, 2)) for d, val in daily]
        p = (pb.get("sleeves") or {}).get(name) or {}
        praw = p.get("rows") or []
        pf_ = None
        _pp = [(r[0], round(r[1] or 0.0, 2)) for r in praw if r and r[0]]
        if _pp and pts:
            anch = str(_pp[0][0] or pb.get("start") or "2026-12-21")
            bt_ = [x for x in pts if x[0] < anch]
            base_lvl = bt_[-1][1] if bt_ else 0.0
            ex_ = [(d, base_lvl + pv_) for d, pv_ in _pp if d >= anch]
            if ex_:
                pts, pf_ = bt_ + ex_, anch
        chart = svg_lines([{"name": name, "color": ROYAL, "pts": pts, "label": False, "paper_from": pf_}], height=190, width=940, pad_r=24)
        peq = praw[-1][2] if praw else None
        pamt = (peq - 10000.0) if peq is not None else None
        ppct = ((peq / 10000.0 - 1) * 100) if peq is not None else None
        chips = ('<div class="chips">'
                 + chip("Backtest P&L %", format(tot, "+.1f") + "%", cls(tot))
                 + chip("Backtest P&L $", ("+" if amt >= 0 else "-") + "$" + format(abs(amt), ",.0f") + " on $10,000", cls(amt))
                 + chip("Paper P&L %", (format(ppct, "+.2f") + "%" if ppct is not None else "—"), cls(ppct))
                 + chip("Paper P&L $", (("+" if pamt >= 0 else "-") + "$" + format(abs(pamt), ",.2f") if pamt is not None else "—"), cls(pamt))
                 + chip("Vol", format(st_.get("vol_pct") or 0, ".1f") + "%")
                 + chip("Max DD", format(st_.get("max_dd_pct") or 0, ".1f") + "%", "neg")
                 + chip("Sharpe", format(st_.get("sharpe") or 0, "+.2f"))
                 + chip("Backtest days", str(st_.get("days") or 0))
                 + chip("Paper equity", ("$" + format(peq, ",.2f")) if peq is not None else "—")
                 + '</div>')
        out.append('<div class="card" style="border-left:6px solid '
                   + ("#4169e1" if klass == "equity" else "#f7931a") + '">'
                   + '<h2>2027 ' + html.escape(name) + '</h2>'
                   + brief(v.get("desc") or "", [v.get("caveat") or "",
                           "Allocation: $10,000 per strategy. Backtest = full history; Paper = since 2026-12-21, marked nightly close."],
                           "2027; paper-marked daily")
                   + '<h3>Trades / instruments</h3><div class="tablewrap"><table><thead><tr><th>Side</th><th>Instrument</th>'
                   '<th class="num">Weight</th><th>Role</th></tr></thead><tbody>' + lr + '</tbody></table></div>'
                   + '<h3>Backtest (cumulative, %)</h3>' + chart + chips + '</div>')
    return "".join(out)


def outlook_2027_equity_card():
    """2027 strategy outlook + long/short equity factor spread, computed from desk prices."""
    pr = load(WS / "memory" / "desk_anchors" / "prices.json") or {}
    end = "2026-12-18"
    pairs = [
        ("A1 self-funded AI vs neoclouds", {"NVDA": .25, "TSM": .25, "AVGO": .25, "ASML": .25}, {"CRWV": .15, "BRUN": .15, "NBIS": .10, "APLD": .10}, [("2026-01-02", "2026 YTD"), ("2025-03-28", "since 2025-03-28")]),
        ("A2 quality vs junk", {"V": .25, "MA": .25, "COST": .25, "MSFT": .25}, {"M": .25, "KSS": .25, "BBWI": .25}, [("2026-01-02", "2026 YTD"), ("2025-03-28", "since 2025-03-28")]),
        ("A3 130/30 core", {"NVDA": .20, "MSFT": .20, "COST": .20, "V": .15, "MA": .15}, {"F": .10, "CCL": .10, "KSS": .10}, [("2026-01-02", "2026 YTD")]),
    ]
    rows = ""
    for name, longs, shorts, wins in pairs:
        for start, lbl in wins:
            lr = sum(w * (_legret(pr, s, start, end) or 0) for s, w in longs.items()) / sum(longs.values())
            sr = sum(w * (_legret(pr, s, start, end) or 0) for s, w in shorts.items()) / sum(shorts.values())
            sp = lr - sr
            rows += ('<tr><td>' + html.escape(name) + '</td><td class="note">' + lbl + '</td>'
                     '<td class="num ' + cls(lr) + '">' + format(lr, "+.1f") + '%</td>'
                     '<td class="num ' + cls(sr) + '">' + format(sr, "+.1f") + '%</td>'
                     '<td class="num ' + cls(sp) + '"><b>' + format(sp, "+.1f") + '%</b></td></tr>')
    b = brief("2027 equity identity: vol re-priced, dispersion monetised, carry with a hedge. Higher-for-longer cost of capital plus an AI capex make-or-break year; the edge moves from owning beta to the quality-of-funding spread, paid-for convexity and carry.",
              ["EQ1 AI make-or-break 130/30 — long self-funded AI capex (NVDA/TSM/AVGO/ASML), short debt-funded neoclouds (CRWV/BRUN/NBIS/APLD); 130% long / 30% short, monthly rebalance.",
               "EQ2 Dispersion with a vol cap — long single-stock straddles on 8 AI names, short SPX/NDX straddle; premium cap 1% of NAV; no options data on this host, so the sleeve is proxy-marked (see note).",
               "EQ3 Rates & credit carry — 5-7y Treasuries plus short-dated quality IG/HY; carry harvested, duration capped at 5y.",
               "EQ4 Broadening — long LLY/GE/MSI/JPM (100%, 25% each) vs short QQQ/IGV mega-tech concentration (50%, 25% each); net long 50%.",
               "EQ5 Market-neutral portable alpha — long V/MCO/SPGI quality tolls 100%, short PYPL/FIS/GPN weaker payments 100%; net 0, gross 200%.",
               "EQ6 Credit RV — long JAAA/LQD safe bonds 100%, short HYG junk 50%; profits from the quality spread (price-only on this page).",
               "EQ7 130/30 compounders — long LLY/COST/V/MA/SPGI at 130%, short junk KSS/M/BBWI at 30%.",
               "Falsifier: Fed cuts hard or real yields fall and AI capex keeps beating -> the 2026 low-correlation, cheap-vol regime persists and only the dispersion leg pays."],
              "2027 calendar year; rebalance monthly")
    return ('<div class="card" style="border-left:6px solid #4169e1"><h2>2027 outlook — equity strategies &amp; long/short factor spread</h2>'
            + b + outlook_stats_table("equity") +
            '<h3>Long/short equity factor spread (price-only, legs equal-weighted, closes to ' + end + ')</h3>'
            '<div class="tablewrap"><table><thead><tr><th>Factor pair</th><th>Window</th><th class="num">Long leg</th>'
            '<th class="num">Short leg</th><th class="num">Spread</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
            '<div class="note">Spread flipped in 2026: in 2025 the junk/neocloud short leg rose with everything (A1 +5.9%, A2 -46.8%); through 2026 the shorts broke while the longs held, widening the spreads. That flip is the crowded-unwind regime. '
            'Monitor the spread, not the legs: a positive spread with both legs up is beta; a positive spread with the short leg falling is the factor edge. '
            'Rules: enter when the trailing 6-month spread is within 1 sigma of its 2-year mean; exit at 1 sigma convergence or when short names turn free-cash-flow positive; kill: 2% sleeve drawdown in 30 days. Gross of costs and borrow. Not investment advice.</div></div>')


def outlook_2027_crypto_card():
    """2027 crypto outlook: real-cash-flow pairs, funding harvest, regime-scaled beta."""
    b = brief("2027 crypto identity: from BTC beta to cash flows and carry. Press estimates BTC ~-58% from highs in 2026; Citi sees zero net ETF inflows in 2027 and JPM left BTC out of its outlook, while Grayscale sees a tokenization breakout led by real cash flows.",
              ["CR1 Real-cash-flow / tokenization long vs BTC beta short — long tokens with fee revenue and real usage (LINK, ONDO, plus the funding-carry candidates screened daily), short BTC or SOL to neutralise beta; rebalance monthly.",
               "CR2 Funding-spike harvest — spot long / perp short only when funding >= 15% APR, 21-day average >= 10%, OI >= $50M and 24h volume >= $20M; hold 2-8 weeks; exit funding < 5% or basis > 1%.",
               "CR3 Regime-scaled crypto beta — BTC/ETH only; 1.0x above the 200-day MA with vol below the 85th percentile, 0.5x below, 0.2x in crisis, cash otherwise; whipsaw is the cost.",
               "CR4 BTC basis carry (always-on) — long spot BTC / short perp, earn funding every day regardless of level.",
               "CR5 Stablecoin / tokenised T-bill — hold stablecoin or tokenised T-bill; daily accrual at the 13-week bill yield (4.29% on 2026-12-18).",
               "CR6 Meteora DLMM LP fees — DLMM LP fees net of divergence loss, weekly paper NAV from the live Meteora sleeve.",
               "CR7 HYPE vs no-cash-flow alts — long HYPE (venue token) vs equal-weight short DOGE/kPEPE/kBONK/WIF/FARTCOIN at 50% notional.",
               "Falsifier: hard Fed cuts / falling real yields and persistent AI capex strength keep the 2026 low-correlation regime alive -> carry compresses and the tokenization pair lags BTC beta."],
              "2027 calendar year; rebalance monthly, funding sleeve weekly")
    fc = load(FUNDING_CARRY) or {}
    rows = fc.get("rows") or []
    if rows:
        best = sorted(rows, key=lambda r: -(r.get("apr_21d") or 0))[:4]
        t = '<div class="tablewrap"><table><thead><tr><th>Funding screen (now)</th><th class="num">APR now</th><th class="num">21d APR</th><th class="num">Basis</th></tr></thead><tbody>'
        for r in best:
            t += '<tr><td>' + html.escape(str(r.get("symbol") or r.get("sym") or "")) + '</td><td class="num">' + format(r.get("apr") or 0, "+.1f") + '%</td><td class="num">' + format(r.get("apr_21d") or 0, "+.1f") + '%</td><td class="num">' + format((r.get("premium") or 0)*100, "+.2f") + '%</td></tr>'
        t += '</tbody></table></div>'
    else:
        t = ''
    return ('<div class="card" style="border-left:6px solid #f7931a"><h2>2027 outlook — crypto strategies</h2>'
            + b + outlook_stats_table("crypto") + t +
            '<div class="note">Crypto sleeve is marked in USD, unhedged funding accrual, gross of fees and slippage except where stated. Paper only. Not investment advice.</div></div>')



PAPERS_JSON = WS / "memory" / "quant" / "papers_research.json"

def leverage_stress_card():
    """Leverage & margin stress — daily tripwire read (spy0dte lev_tripwire / leverage.py).

    Top card of the Markets & Macro tab: explains what the 08:35 SGT leverage alert
    is and what it tracks, and shows the live four-check reading.
    """
    import subprocess
    js = None
    try:
        out = subprocess.run(
            ["python3", "-c",
             "import json, sys; sys.path.insert(0, '/home/hanzhong/spy0dte'); "
             "import leverage as LV; m = LV.build(); sc = LV.score(m); "
             "print(json.dumps({'m': m, 'sc': sc}, default=str))"],
            capture_output=True, text=True, timeout=45, cwd="/home/hanzhong/spy0dte")
        if out.returncode == 0 and out.stdout.strip():
            js = json.loads(out.stdout.strip().splitlines()[-1])
    except Exception as e:
        print("WARN leverage card", e)

    desc = (
        "What this alert is: the market-leverage tripwire that pings Telegram at 08:35 SGT "
        "(Tue-Sat) when stress breaks a threshold &mdash; otherwise it stays silent. "
        "It asks one question: <b>is the market settling, or is forced selling starting?</b> "
        "Margin-call volume is not published anywhere, so the gauge scores four price-based "
        "signatures instead: <b>(1) credit vs equities</b> &mdash; high-yield bonds (HYG) lagging "
        "shares (SPY) by &ge;3pp over 5 sessions, because in a real deleveraging high yield breaks "
        "harder than equities; <b>(2) fear curve</b> &mdash; VIX at or above 3-month VIX "
        "(backwardation = paying up for protection now); <b>(3) panic volume</b> &mdash; SPY down "
        "&ge;0.5% on volume z &ge; +2; <b>(4) risky vs safe debt</b> &mdash; HYG lagging LQD by "
        "&ge;2pp over 5 sessions (flight to quality inside credit). Tiers: 0 ORDERLY &middot; "
        "1-2 SOFTENING &middot; 3 STRESSED &middot; 4 CASCADE."
    )
    out = ['<div class="card">', '<h2>Leverage &amp; margin stress &mdash; daily tripwire</h2>',
           '<p class="desc">' + desc + '</p>']
    if not js:
        out.append('<p class="desc">Live reading unavailable right now (tripwire data fetch failed). '
                   'The alert logic is unchanged; see the 08:35 SGT Telegram message.</p></div>')
        return "".join(out)

    m, sc = js.get("m") or {}, js.get("sc") or {}
    flags = set(sc.get("flags") or [])
    tier = sc.get("tier") or "n/a"
    count = sc.get("count")
    tcls = "neg" if tier in ("STRESSED", "CASCADE") else ("" if tier == "SOFTENING" else "pos")

    def g(k):
        return m.get(k)

    def pct1(x):
        return "n/a" if x is None else format(x, "+.1f") + "%"

    gap = None
    if g("hyg_5d") is not None and g("spy_5d") is not None:
        gap = g("hyg_5d") - g("spy_5d")
    fr = g("fear_ratio")
    vix, v3 = g("vix"), g("vix3m")

    def row(name, rule, val, tripped):
        st = ('<b style="color:var(--neg)">TRIPPED</b>' if tripped else 'clear')
        return ('<tr><td>' + name + '</td><td class="note">' + rule + '</td>'
                '<td class="num">' + val + '</td><td>' + st + '</td></tr>')

    rows = [
        row("Credit vs equities", "HYG trails SPY by &ge;3pp over 5 sessions",
            ("gap " + format(gap, "+.1f") + "pp") if gap is not None else "n/a",
            "credit_vs_equity" in flags),
        row("Fear curve", "VIX &ge; VIX3M (backwardation)",
            ("%.2f (VIX %.1f / 3M %.1f)" % (fr, vix, v3)) if fr is not None and vix is not None and v3 is not None else "n/a",
            "fear_curve" in flags),
        row("Panic volume", "SPY down &ge;0.5% on volume z &ge; +2",
            ("SPY %s, vol z %.1f" % (pct1(g("spy_last_ret")), g("spy_vol_z"))) if g("spy_vol_z") is not None else "n/a",
            "panic_volume" in flags),
        row("Risky vs safe debt", "HYG trails LQD by &ge;2pp over 5 sessions",
            ("gap %+.1fpp" % (g("hyg_5d") - g("lqd_5d"))) if (g("hyg_5d") is not None and g("lqd_5d") is not None) else "n/a",
            "credit_vs_safe" in flags),
    ]

    chips = ('<div class="chips">'
             + chip("Tier", str(sc.get("emoji", "")) + " " + tier, tcls)
             + chip("Checks tripped", ("%d of 4" % count) if count is not None else "n/a", tcls)
             + chip("Credit vs equities (5d)", (format(gap, "+.1f") + "pp") if gap is not None else "n/a",
                    "neg" if "credit_vs_equity" in flags else "")
             + chip("Fear curve", ("%.2f" % fr) if fr is not None else "n/a",
                    "neg" if "fear_curve" in flags else "")
             + chip("5 sessions", "shares " + pct1(g("spy_5d")) + " / HY " + pct1(g("hyg_5d"))
                    + " / safe " + pct1(g("lqd_5d")))
             + '</div>')
    out.append(chips)
    if sc.get("headline"):
        out.append('<p class="desc"><b>' + html.escape(str(sc["headline"])) + '</b></p>')
    out.append('<table><thead><tr><th>Check</th><th>Trip threshold</th><th class="num">Now</th>'
               '<th>Status</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table>')
    out.append('<div class="note">Data as of ' + html.escape(str(g("asof") or "n/a"))
               + ' &middot; source: spy0dte lev_tripwire (HYG/LQD/SPY, ^VIX, ^VIX3M daily closes)'
               ' &middot; For Hz\'s reference</div>')
    out.append('</div>')
    return "".join(out)

def crypto_report_card():
    """Latest CryptoTrade daily report (vault md) as a card: stance, book, actions, rejects, audit."""
    import re as _re
    d = VAULT / "Memory/CryptoTrade"
    files = sorted(d.glob("20[0-9][0-9]-[0-9][0-9]-[0-9][0-9].md"))
    if not files:
        return ""
    f = files[-1]
    txt = f.read_text(errors="replace")

    def md(x):
        x = html.escape(x)
        return _re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", x)

    def sect(num):
        m = _re.search(r"^## " + str(num) + r"\. ([^\n]+)\n(.*?)(?=^## |\Z)", txt, _re.M | _re.S)
        return (m.group(1).strip(), m.group(2).strip()) if m else ("", "")

    s1_title, s1_body = sect(1)
    s3_title, s3_body = sect(3)
    s4_title, s4_body = sect(4)
    s5_title, s5_body = sect(5)
    s6_title, s6_body = sect(6)
    s7_title, s7_body = sect(7)

    stance_line = ""
    for ln in s1_body.splitlines():
        if ln.startswith("**") and ln.endswith("**"):
            stance_line = ln.strip("*")
            break
    mirror = [ln.strip().lstrip("- ").strip() for ln in s3_body.splitlines() if ln.strip().startswith("- ")]
    recs = _re.findall(r"^### 4\.\d+ [^\n]*?— \*\*(.+?)\*\*(.*)$", txt, _re.M)
    book_line = ""
    for ln in s6_body.splitlines():
        if "Equity" in ln and "base" not in ln:
            book_line = ln.strip().strip("*")
            break
    audit = [ln.strip().lstrip("- ").strip() for ln in s7_body.splitlines() if ln.strip().startswith("- ")]
    rej_li = [ln.strip().lstrip("- ").strip() for ln in s5_body.splitlines() if ln.strip().startswith("- ")]

    stance_clean = _re.sub(r"\*\*", "", s1_title.split("—", 1)[1].strip()) if "—" in s1_title else _re.sub(r"\*\*", "", s1_title)
    st_word = "neg" if "BEAR" in stance_clean.upper() else ("pos" if "BULL" in stance_clean.upper() else "")
    recs_clean = _re.sub(r"\*\*", "", s4_title)
    rej_clean = _re.sub(r"\*\*", "", s5_title).replace("Rejections ", "")
    title_clean = _re.sub(r"\*\*", "", s4_title)

    chips = ('<div class="chips">' + chip("Stance", stance_clean, st_word)
             + chip("Recommendations", recs_clean.replace("Recommendations — ", ""))
             + chip("Rejections", rej_clean) + '</div>')
    out = ['<div class="card"><h2>Crypto trade — latest run (' + html.escape(f.stem) + ', 22:00 SGT)</h2>']
    out.append(chips)
    if stance_line:
        out.append('<p class="desc">' + md(stance_line) + '</p>')
    if book_line:
        out.append('<p class="desc">' + md(book_line) + '</p>')
    if recs:
        out.append('<ul>' + "".join('<li><b>' + md(r[0]) + '</b> — ' + md(_re.sub(r"^\s*—\s*", "", r[1]).strip()) + '</li>' for r in recs) + '</ul>')
    if rej_li:
        out.append('<p class="desc"><b>Rejected:</b> ' + md("; ".join(rej_li)) + '</p>')
    if mirror:
        out.append('<p class="desc"><b>HF mirror:</b> ' + md(" ".join(mirror)) + '</p>')
    if audit:
        out.append('<p class="desc"><b>Audit:</b> ' + md(" ".join(audit)) + '</p>')
    out.append('</div>')
    return "".join(out)


def papers_pane():
    d = load(PAPERS_JSON) or {}
    def block(title, key, sub):
        items = d.get(key) or []
        out = ['<div class="card"><h2>' + html.escape(title) + '</h2>',
               '<p class="desc">' + html.escape(sub) + '</p>']
        if not items:
            out.append('<p class="desc">No papers recorded yet.</p></div>')
            return ''.join(out)
        out.append('<div class="tablewrap"><table><thead><tr><th>Paper</th><th>Venue / Year</th><th>Brief</th><th>Strategy</th><th>Instrument</th><th>Status</th></tr></thead><tbody>')
        for it in items:
            acc = str(it.get('status', '')).upper() == 'ACCEPTED'
            badge = ('<span style="background:#0b7a3b;color:#fff;border-radius:5px;padding:1px 6px;font-size:11px;font-weight:700">ACCEPTED</span>' if acc
                     else '<span style="background:#e2e8f0;color:#0b1220;border-radius:5px;padding:1px 6px;font-size:11px">' + html.escape(str(it.get('status', 'REVIEW'))) + '</span>')
            note = it.get('accepted_note') or ''
            out.append('<tr><td><b>' + html.escape(str(it.get('title', ''))) + '</b></td>' +
                       '<td>' + html.escape(str(it.get('venue', ''))) + ' · ' + html.escape(str(it.get('year', ''))) + '</td>' +
                       '<td>' + html.escape(str(it.get('brief', ''))) + '</td>' +
                       '<td>' + html.escape(str(it.get('strategy', ''))) + '</td>' +
                       '<td>' + html.escape(str(it.get('instrument', ''))) + '</td>' +
                       '<td>' + badge + (('<br><span class="tmuted">' + html.escape(note) + '</span>') if note else '') + '</td></tr>')
        out.append('</tbody></table></div></div>')
        return ''.join(out)
    eq = block('Equity research papers', 'equity', 'Equity quant papers reviewed in the Quant Research ledger and venue scans. ACCEPTED = the strategy is implemented in a live or paper sleeve.')
    cr = block('Crypto research papers', 'crypto', 'Crypto papers reviewed in the weekly crypto strategy reviews. ACCEPTED = the strategy is implemented in the 2027 crypto paper book.')
    return eq + cr



def _op_svg_strike(chain, spot, mp, which, title, sub):
    """Diverging strike chart: calls right (purple), puts left (blue). which = 'oi' | 'vol'."""
    rows = []
    for r0 in chain or []:
        try:
            k = float(r0.get("strike") or 0)
        except Exception:
            continue
        if not k or (spot and abs(k / spot - 1) > 0.02):
            continue
        rows.append((k, float(r0.get("call_" + which) or 0), float(r0.get("put_" + which) or 0)))
    if not rows:
        return '<div class="opt-chart"><h4>' + title + '</h4><div class="opt-note">no chain rows in &plusmn;2% of spot</div></div>'
    rows.sort(key=lambda t: t[0])
    if len(rows) > 26:
        rows = sorted(sorted(rows, key=lambda t: abs(t[0] - (spot or t[0])))[:26], key=lambda t: t[0])
    M = max([max(c, pv) for _, c, pv in rows] + [1.0])
    rowH, padT, padB, left, right, W = 12.0, 36, 18, 74, 16, 820
    H = padT + rowH * len(rows) + padB
    cx = left + (W - left - right) / 2.0
    half = (W - left - right) / 2.0 - 3
    out = ['<div class="opt-chart"><h4>' + title + '</h4><div class="opt-sub">' + sub + '</div>',
           '<svg viewBox="0 0 ' + str(W) + ' ' + str(int(H)) + '" role="img" aria-label="' + html.escape(title) + '" xmlns="http://www.w3.org/2000/svg">',
           '<rect x="0" y="0" width="' + str(W) + '" height="' + str(int(H)) + '" fill="#ffffff"/>']
    def yrow(k):
        best = min(range(len(rows)), key=lambda i: abs(rows[i][0] - k))
        return padT + best * rowH + rowH / 2.0, rows[best][0]
    if spot:
        ys, _ = yrow(spot)
        out.append('<line x1="' + str(left) + '" y1="' + ("%.1f" % ys) + '" x2="' + str(W - right) + '" y2="' + ("%.1f" % ys) + '" stroke="#d97706" stroke-width="1" stroke-dasharray="3 2"/>')
        out.append('<text x="' + str(W - right) + '" y="' + ("%.1f" % (ys - 3)) + '" font-size="13" fill="#b45309" text-anchor="end">spot ' + ("%.2f" % spot) + '</text>')
    if mp:
        ym, _ = yrow(float(mp))
        out.append('<line x1="' + str(left) + '" y1="' + ("%.1f" % ym) + '" x2="' + str(W - right) + '" y2="' + ("%.1f" % ym) + '" stroke="#be185d" stroke-width="1" stroke-dasharray="4 2"/>')
        out.append('<text x="' + str(left) + '" y="' + ("%.1f" % (ym + 9)) + '" font-size="13" fill="#9d174d" text-anchor="start">max pain ' + ("%.0f" % float(mp)) + '</text>')
    out.append('<line x1="' + str(cx) + '" y1="' + str(padT - 4) + '" x2="' + str(cx) + '" y2="' + str(int(H - padB)) + '" stroke="#cbd5e1" stroke-width="1"/>')
    for i, (k, c, pv) in enumerate(rows):
        y = padT + i * rowH
        if i % 3 == 0 or (spot and abs(k - spot) < 0.02):
            out.append('<text x="' + str(left - 4) + '" y="' + ("%.1f" % (y + rowH - 1)) + '" font-size="13" fill="#334155" text-anchor="end">' + ("%.0f" % k) + '</text>')
        if c > 0:
            w = max(0.8, c / M * half)
            out.append('<rect x="' + str(cx) + '" y="' + ("%.1f" % (y + 0.8)) + '" width="' + ("%.1f" % w) + '" height="' + ("%.1f" % (rowH - 1.6)) + '" fill="#16a34a" opacity="0.92"/>')
        if pv > 0:
            w = max(0.8, pv / M * half)
            out.append('<rect x="' + ("%.1f" % (cx - w)) + '" y="' + ("%.1f" % (y + 0.8)) + '" width="' + ("%.1f" % w) + '" height="' + ("%.1f" % (rowH - 1.6)) + '" fill="#dc2626" opacity="0.88"/>')
    out.append('<text x="' + str(cx - 4) + '" y="20" font-size="14" fill="#b91c1c" text-anchor="end">&#9668; puts ' + ('OI' if which == 'oi' else 'vol') + '</text>')
    out.append('<text x="' + str(cx + 4) + '" y="20" font-size="14" fill="#15803d" text-anchor="start">calls ' + ('OI' if which == 'oi' else 'vol') + ' &#9658;</text>')
    if which == "vol" and sum(c + pv for _, c, pv in rows) <= 0:
        out.append('<text x="' + str(W / 2) + '" y="' + ("%.1f" % (padT + rowH * len(rows) / 2.0)) + '" font-size="14" fill="#9f1239" text-anchor="middle" font-weight="600">no volume printed yet &mdash; feed is pre-open / closed</text>')
    out.append('<text x="' + str(W / 2) + '" y="' + str(int(H - 1)) + '" font-size="12" fill="#64748b" text-anchor="middle">strike &plusmn;2% of spot &middot; max bar ' + format(int(round(M)), ",") + '</text>')
    out.append('</svg></div>')
    return "".join(out)


def _op_svg_expiry(exps, focus_expiry, limit=10):
    """Open interest by expiry: top expiries by total OI, call (purple) vs put (blue) bars."""
    rows = sorted(exps or [], key=lambda e: (e.get("call_oi") or 0) + (e.get("put_oi") or 0), reverse=True)[:limit]
    if not rows:
        return ''
    M = max([max(e.get("call_oi") or 0, e.get("put_oi") or 0) for e in rows] + [1])
    rowH, padT, padB, left, right, W = 30, 30, 14, 128, 96, 820
    H = padT + rowH * len(rows) + padB
    half = W - left - right - 2
    def kf(v):
        v = float(v or 0)
        return ("%.1fk" % (v / 1000.0)) if v >= 1000 else ("%.0f" % v)
    out = ['<div class="opt-chart"><h4>Open interest by expiry &mdash; where the bets sit across dates</h4>'
           '<div class="opt-sub">top ' + str(len(rows)) + ' expiries by total OI &middot; green = calls &middot; red = puts</div>',
           '<svg viewBox="0 0 ' + str(W) + ' ' + str(int(H)) + '" role="img" aria-label="Open interest by expiry" xmlns="http://www.w3.org/2000/svg">',
           '<rect x="0" y="0" width="' + str(W) + '" height="' + str(int(H)) + '" fill="#ffffff"/>']
    for i, e in enumerate(rows):
        y = padT + i * rowH
        lab = str(e.get("expiry"))[5:] + " " + str(e.get("dte")) + "d"
        on = e.get("expiry") == focus_expiry
        out.append('<text x="' + str(left - 5) + '" y="' + ("%.1f" % (y + 13)) + '" font-size="13" fill="' + ("#4c1d95" if on else "#334155") + '" font-weight="' + ("700" if on else "400") + '" text-anchor="end">' + html.escape(lab) + '</text>')
        c = e.get("call_oi") or 0
        pv = e.get("put_oi") or 0
        wc = max(0.8, c / M * (half - 42))
        wp = max(0.8, pv / M * (half - 42))
        out.append('<rect x="' + str(left) + '" y="' + ("%.1f" % (y + 2)) + '" width="' + ("%.1f" % wc) + '" height="9" fill="#16a34a" opacity="0.92"/>')
        out.append('<rect x="' + str(left) + '" y="' + ("%.1f" % (y + 13)) + '" width="' + ("%.1f" % wp) + '" height="9" fill="#dc2626" opacity="0.88"/>')
        out.append('<text x="' + ("%.1f" % (left + wc + 5)) + '" y="' + ("%.1f" % (y + 12)) + '" font-size="12" fill="#15803d" font-weight="600">call ' + kf(c) + '</text>')
        out.append('<text x="' + ("%.1f" % (left + wp + 5)) + '" y="' + ("%.1f" % (y + 23)) + '" font-size="12" fill="#b91c1c" font-weight="600">put ' + kf(pv) + '</text>')
    out.append('</svg></div>')
    return "".join(out)


def spy_options_pane():
    """SPY option-chain tab: max-pain, expected move, where bets are placed, expiry map."""
    try:
        import spy_options as SO
    except Exception as e:
        return '<div class="opt-card"><div class="opt-head"><h2>SPY Option Chain</h2></div><div class="body"><div class="empty">spy_options module missing: ' + html.escape(str(e)) + '</div></div></div>'
    d = SO.refresh()
    if not d.get("ok"):
        d = SO.load()
    if not d.get("ok"):
        return ('<div class="opt-card"><div class="opt-head"><h2>SPY Option Chain</h2>'
                '<p>maximum-pain.com feed (Schwab) &middot; max pain, open interest, volume</p></div>'
                '<div class="body"><div class="empty">feed unavailable: ' + html.escape(str(d.get("error") or "no cache")) + '</div></div></div>')
    spot = float(d.get("spot") or 0)
    f = d.get("focus") or {}
    exps = d.get("expiries") or []
    def fi(n):
        try:
            return format(int(round(float(n))), ",")
        except Exception:
            return "&mdash;"
    def one(x, nd=2):
        try:
            return ("%." + str(nd) + "f") % float(x)
        except Exception:
            return "&mdash;"
    def sgn(x, suffix=""):
        try:
            return ("%+.2f" % float(x)) + suffix
        except Exception:
            return "&mdash;"
    mp = f.get("max_pain")
    mpd = f.get("max_pain_dist_pct")
    em = f.get("expected_move")
    emp = f.get("expected_move_pct")
    pcr = f.get("pcr_oi")
    gex = f.get("net_gex_1pct")
    out = []
    out.append('<div class="opt-card"><div class="opt-head"><h2>SPY Option Chain &mdash; max pain, open interest &amp; where the bets are</h2>'
               '<p>Feed: maximum-pain.com option chain (Schwab-sourced) + CBOE delayed quotes for volume &middot; chain as of ' + html.escape(str(d.get("chain_as_of") or d.get("fetched") or "n/a")) + ((' &middot; CBOE as of ' + html.escape(str(d.get("cboe_ts")))) if d.get("cboe_ts") else '') + '</p></div><div class="body">')
    # tiles
    out.append('<div class="opt-tiles">')
    out.append('<div class="opt-tile"><div class="tname">SPY spot</div><div class="tval">$' + one(spot) + '</div><div class="tmuted">close / last quote in feed</div></div>')
    out.append('<div class="opt-tile"><div class="tname">Focus expiry</div><div class="tval">' + html.escape(str(f.get("expiry") or "&mdash;")) + '</div><div class="tmuted">' + str(f.get("dte")) + ' DTE &middot; ' + str(f.get("strikes_n")) + ' strikes</div></div>')
    out.append('<div class="opt-tile"><div class="tname">Max-pain pin</div><div class="tval">$' + (one(mp, 0) if mp is not None else "&mdash;") + '</div><div class="tmuted">' + ((sgn(mpd, "%") + " vs spot") if mpd is not None else "n/a") + '</div></div>')
    out.append('<div class="opt-tile"><div class="tname">Expected move (ATM straddle)</div><div class="tval">&plusmn;$' + one(em) + '</div><div class="tmuted">&plusmn;' + one(emp) + '% &middot; $' + one(spot - (em or 0)) + '&ndash;$' + one(spot + (em or 0)) + '</div></div>')
    out.append('<div class="opt-tile"><div class="tname">Put/Call OI</div><div class="tval">' + (one(pcr) if pcr is not None else "&mdash;") + '</div><div class="tmuted">' + fi(f.get("put_oi")) + ' puts vs ' + fi(f.get("call_oi")) + ' calls</div></div>')
    try:
        _gm = float(gex) / 1e6
        _gmtxt = ('+' if _gm >= 0 else '&minus;') + '$' + ('{:,.1f}'.format(abs(_gm))) + 'M'
    except Exception:
        _gmtxt = "&mdash;"
    out.append('<div class="opt-tile"><div class="tname">Net-gamma proxy (per 1% move)</div><div class="tval">' + _gmtxt + '</div><div class="tmuted">net gamma in $ millions per 1% SPY move &middot; call gamma minus put gamma &middot; sign proxy only</div></div>')
    out.append('</div>')
    # charts: OI + volume by strike (focus expiry), OI by expiry
    out.append('<h3>Charts &mdash; open interest &amp; volume by strike (focus expiry ' + html.escape(str(f.get("expiry"))) + ')</h3>')
    out.append('<div class="opt-charts">')
    out.append(_op_svg_strike(f.get("chain"), spot, mp, "oi", "Open interest by strike", "green = calls &middot; red = puts &middot; dashed = spot &amp; max-pain pin"))
    out.append(_op_svg_strike(f.get("chain"), spot, mp, "vol", "Volume by strike", "green = calls &middot; red = puts &middot; CBOE delayed consolidated volume"))
    out.append(_op_svg_expiry(exps, f.get("expiry")))
    out.append('</div>')
    # chain table near spot
    out.append('<h3>Strike ladder around spot &mdash; ' + html.escape(str(f.get("expiry"))) + ' expiry</h3>')
    out.append('<div class="tablewrap"><table><thead><tr><th class="num">Strike</th><th class="num c-call">Call OI</th><th class="num c-call">Call vol</th><th class="num c-call">Call IV</th><th class="num c-put">Put IV</th><th class="num c-put">Put OI</th><th class="num c-put">Put vol</th><th class="num">Net gamma $/1%</th></tr></thead><tbody>')
    rows = f.get("chain") or []
    shown = 0
    for r0 in rows:
        k = float(r0.get("strike") or 0)
        if spot and abs(k / spot - 1) > 0.10:
            continue
        shown += 1
        cls = ' class="opt-spot"' if spot and abs(k - spot) < 0.01 else ''
        out.append('<tr' + cls + '><td class="num"><b>' + one(k, 0) + '</b></td><td class="num">' + fi(r0.get("call_oi")) + '</td><td class="num">' + fi(r0.get("call_vol")) + '</td><td class="num">' + one(r0.get("civ"), 1) + '</td><td class="num">' + one(r0.get("piv"), 1) + '</td><td class="num">' + fi(r0.get("put_oi")) + '</td><td class="num">' + fi(r0.get("put_vol")) + '</td><td class="num">' + fi(r0.get("gex")) + '</td></tr>')
    out.append('</tbody></table></div>')
    # expiry ladder
    out.append('<h3>Expiry ladder &mdash; where the pin sits</h3><div class="tablewrap"><table><thead><tr><th>Expiry</th><th class="num">DTE</th><th class="num c-call">Call OI</th><th class="num c-put">Put OI</th><th class="num c-call">Call vol</th><th class="num c-put">Put vol</th><th class="num">P/C OI</th><th class="num">Max pain</th><th class="num">Pin vs spot</th><th class="num">Exp. move &plusmn;$</th><th class="num">Exp. move &plusmn;%</th></tr></thead><tbody>')
    for e in exps:
        cls = ' class="opt-row"' if e.get("expiry") == f.get("expiry") else ''
        out.append('<tr' + cls + '><td>' + html.escape(str(e.get("expiry"))) + '</td><td class="num">' + str(e.get("dte")) + '</td><td class="num">' + fi(e.get("call_oi")) + '</td><td class="num">' + fi(e.get("put_oi")) + '</td><td class="num">' + fi(e.get("call_vol")) + '</td><td class="num">' + fi(e.get("put_vol")) + '</td><td class="num">' + (one(e.get("pcr_oi")) if e.get("pcr_oi") is not None else "&mdash;") + '</td><td class="num">$' + (one(e.get("max_pain"), 0) if e.get("max_pain") else "&mdash;") + '</td><td class="num">' + (sgn(e.get("max_pain_dist_pct"), "%") if e.get("max_pain_dist_pct") is not None else "&mdash;") + '</td><td class="num">' + one(e.get("expected_move")) + '</td><td class="num">' + one(e.get("expected_move_pct")) + '%</td></tr>')
    out.append('</tbody></table></div>')
    # reading bullets
    out.append('<p class="desc"><b>What this means:</b> the nearest expiry (' + html.escape(str(f.get("expiry"))) + ', ' + str(f.get("dte")) + ' DTE) has its <b>max-pain pin at $' + (one(mp, 0) if mp is not None else "&mdash;") + '</b>'
               + (', ' + sgn(mpd, '%') + ' from spot' if mpd is not None else '')
               + '. That is the strike where total option value paid out is smallest &mdash; expiry tends to gravitate there. The ATM straddle prices a &plusmn;$' + one(em) + ' (' + one(emp) + '%) move by expiry; the pin sits inside that band.</p>')
    _nxt = next((e for e in exps if e.get("expiry") != f.get("expiry") and (e.get("call_oi",0) + e.get("put_oi",0)) > 1000), None)
    if _nxt:
        out.append('<p class="desc"><b>Expiry suggestion:</b> for same-day/next-day positioning the focus is <b>' + html.escape(str(f.get("expiry"))) + '</b> (pin $' + (one(mp, 0) if mp is not None else "&mdash;") + ', expected move &plusmn;$' + one(em) + '). For a non-0DTE view the next liquid expiry is <b>' + html.escape(str(_nxt.get("expiry"))) + '</b> (' + str(_nxt.get("dte")) + ' DTE) with max pain $' + one(_nxt.get("max_pain"), 0) + ', P/C OI ' + one(_nxt.get("pcr_oi")) + ' and expected move &plusmn;$' + one(_nxt.get("expected_move")) + '.</p>')
    out.append('<p class="desc"><b>Where the bets are placed (nearest expiry, by open interest):</b> '
               + 'call OI is concentrated at ' + ', '.join('$' + one(k, 0) + ' (' + fi(v) + ')' for k, v in (f.get("top_call_oi") or [])[:3])
               + '; put OI at ' + ', '.join('$' + one(k, 0) + ' (' + fi(v) + ')' for k, v in (f.get("top_put_oi") or [])[:3]) + '. '
               + 'Call wall $' + (one(f.get("call_wall"), 0) if f.get("call_wall") else "&mdash;") + ' &middot; put wall $' + (one(f.get("put_wall"), 0) if f.get("put_wall") else "&mdash;") + '.</p>')
    # boxes
    out.append('<div class="opt-grid">')
    def box(title, pairs, kind):
        s = '<div class="opt-box"><h4>' + title + '</h4>'
        if not pairs:
            s += '<div class="opt-note">no data</div>'
        for k, v in pairs:
            s += '<span class="opt-chip">$' + one(k, 0) + ' &middot; ' + fi(v) + '</span>'
        return s + '</div>'
    out.append(box('Largest call OI strikes', (f.get("top_call_oi") or [])[:5], "c"))
    out.append(box('Largest put OI strikes', (f.get("top_put_oi") or [])[:5], "p"))
    out.append(box('Busiest strikes by volume', (f.get("top_volume") or [])[:5], "v"))
    out.append('</div>')
    out.append('<p class="opt-note">Strikes within &plusmn;10% of spot (' + str(shown) + ' shown). Volume is CBOE delayed consolidated volume (fills even before the open; intraday lags ~15 min); OI is updated each morning by the OCC feed behind maximum-pain.com and matches CBOE OI strike-for-strike. Max pain = strike minimising total option payout at expiry (writers&rsquo; max gain). Expected move = ATM call+put mid. Net gamma proxy = &Sigma;(call &gamma;&middot;OI &minus; put &gamma;&middot;OI)&middot;100&middot;S&sup2;&middot;0.01; sign is a positioning proxy, not a dealer book.</p>')
    out.append('</div></div>')
    return "".join(out)


def main():
    bm = get_benchmarks()
    cmeta, crows = rows_crypto()
    zmeta, zrows = rows_0dte()
    mmeta, mrows = rows_meteora()
    tmeta, trows = load_theme()
    anc = load_anchors()
    neu_early = load(NEUTRAL)
    desk = load(DESK_LS)
    news = load(NEWS)

    c_eq = sorted([(r["date"], r["equity"]) for r in crows if r["equity"] is not None])
    z_eqp = sorted([(r["date"], r["equity"]) for r in zrows if r["equity"] is not None])
    m_eqp = sorted([(r["date"], r["nav"]) for r in mrows if r["nav"] is not None])
    t_eq_ptr = sorted([(r["date"], r["eq_hedged"]) for r in trows])
    z_eq = step_daily(z_eqp)
    m_eq = step_daily(m_eqp)
    t_eq = step_daily(t_eq_ptr) if t_eq_ptr else []

    cst, zst, mst = stats(c_eq), stats(z_eq), stats(m_eq)
    tst = stats(t_eq) if t_eq else {}

    # group combined series
    cr_group = combine_books([c_eq, m_eq]) if c_eq and m_eq else (c_eq or m_eq)
    eq_group = combine_books([s for s in (z_eq, t_eq) if s])
    cr_st, eq_st = stats(cr_group), stats(eq_group)

    c_start = c_eq[0][0] if c_eq else TODAY
    z_start = z_eq[0][0] if z_eq else TODAY
    m_start = m_eq[0][0] if m_eq else TODAY

    def bench_ret(key, start, end):
        b = bm.get(key) or []
        v0, v1 = b_at(b, start), b_at(b, end)
        return ((v1 / v0 - 1) * 100) if (v0 and v1) else None

    c_btc = bench_ret("btc", c_start, c_eq[-1][0]) if c_eq else None
    c_spy = bench_ret("spy", c_start, c_eq[-1][0]) if c_eq else None
    z_spy = bench_ret("spy", z_start, z_eq[-1][0]) if z_eq else None
    z_qqq = bench_ret("qqq", z_start, z_eq[-1][0]) if z_eq else None
    m_btc = bench_ret("btc", m_start, m_eq[-1][0]) if m_eq else None
    m_sol = bench_ret("sol", m_start, m_eq[-1][0]) if m_eq else None
    t_smh = t_spy = None
    if t_eq:
        t_smh = bench_ret("smh", t_eq[0][0], t_eq[-1][0])
        t_spy = bench_ret("spy", t_eq[0][0], t_eq[-1][0])

    # group charts
    cr_dates = [d for d, _ in cr_group]
    cr_base0 = (cmeta.get("base") or 0) + (mmeta.get("base") or 0)
    cr_chart = pair_charts([
        dict(name="Crypto books", color=MAROON, pts=pct_series(cr_group), w=2.6),
        dict(name="BTC", color=BTC_C, pts=norm_bench(bm.get("btc", []), cr_dates[0], cr_dates), dash=True),
        dict(name="SOL", color=SOL_C, pts=norm_bench(bm.get("sol", []), cr_dates[0], cr_dates), dash=True),
    ], [
        dict(name="Crypto books", color=MAROON, pts=abs_from_pct(pct_series(cr_group), cr_base0), w=2.6),
        dict(name="BTC", color=BTC_C, pts=bench_abs(bm.get("btc", []), cr_dates[0], cr_dates, cr_base0), dash=True),
        dict(name="SOL", color=SOL_C, pts=bench_abs(bm.get("sol", []), cr_dates[0], cr_dates, cr_base0), dash=True),
    ], cr_base0) if cr_group else '<div class="empty">no crypto data</div>'
    eq_dates = [d for d, _ in eq_group]
    eq_base0 = (zmeta.get("base") or 0) + ((tmeta.get("base") or 0) if tmeta.get("equity") is not None else 0)
    eq_chart = pair_charts([
        dict(name="Equity books", color=ROYAL, pts=pct_series(eq_group), w=2.6),
        dict(name="SPY", color=SPY_C, pts=norm_bench(bm.get("spy", []), eq_dates[0], eq_dates), dash=True),
        dict(name="QQQ", color=QQQ_C, pts=norm_bench(bm.get("qqq", []), eq_dates[0], eq_dates), dash=True),
    ], [
        dict(name="Equity books", color=ROYAL, pts=abs_from_pct(pct_series(eq_group), eq_base0), w=2.6),
        dict(name="SPY", color=SPY_C, pts=bench_abs(bm.get("spy", []), eq_dates[0], eq_dates, eq_base0), dash=True),
        dict(name="QQQ", color=QQQ_C, pts=bench_abs(bm.get("qqq", []), eq_dates[0], eq_dates, eq_base0), dash=True),
    ], eq_base0) if eq_group else '<div class="empty">no equity data</div>'

    c_chart = pair_charts([
        dict(name="Crypto book", color=MAROON, pts=pct_series(c_eq, cmeta.get("base"))),
        dict(name="BTC", color=BTC_C, pts=norm_bench(bm.get("btc", []), c_start, [d for d, _ in c_eq]), dash=True),
        dict(name="SPY", color=SPY_C, pts=norm_bench(bm.get("spy", []), c_start, [d for d, _ in c_eq]), dash=True),
    ], [
        dict(name="Crypto book", color=MAROON, pts=abs_from_pct(pct_series(c_eq, cmeta.get("base")), cmeta.get("base") or 0)),
        dict(name="BTC", color=BTC_C, pts=bench_abs(bm.get("btc", []), c_start, [d for d, _ in c_eq], cmeta.get("base") or 0), dash=True),
        dict(name="SPY", color=SPY_C, pts=bench_abs(bm.get("spy", []), c_start, [d for d, _ in c_eq], cmeta.get("base") or 0), dash=True),
    ], cmeta.get("base") or 0)
    z_chart = pair_charts([
        dict(name="0DTE book", color=ROYAL, pts=pct_series(z_eq, zmeta.get("base"))),
        dict(name="SPY", color=SPY_C, pts=norm_bench(bm.get("spy", []), z_start, [d for d, _ in z_eq]), dash=True),
        dict(name="QQQ", color=QQQ_C, pts=norm_bench(bm.get("qqq", []), z_start, [d for d, _ in z_eq]), dash=True),
    ], [
        dict(name="0DTE book", color=ROYAL, pts=abs_from_pct(pct_series(z_eq, zmeta.get("base")), zmeta.get("base") or 0)),
        dict(name="SPY", color=SPY_C, pts=bench_abs(bm.get("spy", []), z_start, [d for d, _ in z_eq], zmeta.get("base") or 0), dash=True),
        dict(name="QQQ", color=QQQ_C, pts=bench_abs(bm.get("qqq", []), z_start, [d for d, _ in z_eq], zmeta.get("base") or 0), dash=True),
    ], zmeta.get("base") or 0)
    m_chart = pair_charts([
        dict(name="Meteora LP", color=MAROON, pts=pct_series(m_eq, mmeta.get("base"))),
        dict(name="BTC", color=BTC_C, pts=norm_bench(bm.get("btc", []), m_start, [d for d, _ in m_eq]), dash=True),
        dict(name="SOL", color=SOL_C, pts=norm_bench(bm.get("sol", []), m_start, [d for d, _ in m_eq]), dash=True),
    ], [
        dict(name="Meteora LP", color=MAROON, pts=abs_from_pct(pct_series(m_eq, mmeta.get("base")), mmeta.get("base") or 0)),
        dict(name="BTC", color=BTC_C, pts=bench_abs(bm.get("btc", []), m_start, [d for d, _ in m_eq], mmeta.get("base") or 0), dash=True),
        dict(name="SOL", color=SOL_C, pts=bench_abs(bm.get("sol", []), m_start, [d for d, _ in m_eq], mmeta.get("base") or 0), dash=True),
    ], mmeta.get("base") or 0)

    c_bars = svg_bars([(r["date"], r["pnl"]) for r in crows if r["pnl"] is not None])
    z_bars = svg_bars([(r["date"], r["pnl"]) for r in zrows if r["pnl"] is not None])
    m_bars = svg_bars([(r["date"], r["pnl"]) for r in mrows if r["pnl"] is not None])

    # ---- anchor backtest block
    anc_html = ""
    if anc and anc.get("anchors"):
        A = anc["anchors"]
        common = max(a["start"] for a in A)
        cols = [ROYAL, MAROON, "#b45309"]
        series = []
        for i, a in enumerate(A):
            wk = [(d, v) for d, v in a["weekly"] if d >= common]
            if not wk:
                continue
            base = wk[0][1]
            short = a["name"].replace("anchor", "A").split("_")[0]
            pts_ = [(d, (v / base - 1) * 100) for d, v in wk]
            pf_ = None
            _ap = (load(ANCHORS_PAPER) or {}).get("anchors") or {}
            _pa = _ap.get(a.get("name")) or {}
            _arows = _pa.get("rows") or []
            if _arows:
                anch = str(_arows[0].get("date") or (load(ANCHORS_PAPER) or {}).get("start") or "2026-12-23")
                bt_ = [x for x in pts_ if x[0] < anch]
                base_lvl = bt_[-1][1] if bt_ else 0.0
                ex_ = [(r["date"], base_lvl + (r.get("ret_pct") or 0)) for r in _arows if r.get("date", "") >= anch]
                if ex_:
                    pts_, pf_ = bt_ + ex_, anch
            series.append(dict(name=short, color=cols[i % len(cols)], pts=pts_, paper_from=pf_))
        all_dates = sorted(set(d for s in series for d, _ in s["pts"]))
        series.append(dict(name="SPY", color=SPY_C, dash=True, pts=norm_bench(bm.get("spy", []), common, all_dates)))
        series.append(dict(name="QQQ", color=QQQ_C, dash=True, pts=norm_bench(bm.get("qqq", []), common, all_dates)))
        series_abs = [dict(name=x["name"], color=x["color"], pts=abs_from_pct(x["pts"], 100), dash=x.get("dash"), paper_from=x.get("paper_from")) for x in series]
        anc_chart = pair_charts(series, series_abs, 100)
        rows_html = ""
        for a in A:
            rows_html += ('<tr><td>' + html.escape(a["label"]) + '</td><td class="note">' + a["start"] + ' → ' + a["end"] + '</td>'
                          '<td class="num ' + cls(a["total"]) + '">' + pct(a.get("total")) + '</td>'
                          '<td class="num ' + cls(a.get("cagr")) + '">' + pct(a.get("cagr")) + '</td>'
                          '<td class="num neg">' + pct(a.get("mdd")) + '</td>'
                          '<td class="num">' + pct(a.get("vol"), 1) + '</td>'
                          '<td class="num">' + format(a.get("sharpe", 0), ".2f") + '</td>'
                          '<td class="num">' + (format(a["beta_SPY"], ".2f") if a.get("beta_SPY") is not None else "—") + '</td>'
                          '<td class="num ' + cls(a.get("ret_SPY")) + '">' + pct(a.get("ret_SPY")) + '</td></tr>')
        anc_brief = brief('backtest of the three desk baskets (A1–A3), daily rebalanced to the stated weights.',
                          ['A1 Thematic AI capex — long the strong semis (NVDA, TSM, AVGO, ASML), short the weaker, cash-burning neoclouds (CRWV 15%, BRUN 15%, NBIS 10%, APLD 10% — the ATM-funded group): 100% long / 50% short.',
                           'A2 Quality long / junk short — long V, MA, COST, MSFT (high-ROIC compounders, net cash); short M, KSS, BBWI (falling-sales department stores, leveraged): 100% / 50%.',
                           'A3 130/30 core — 130% long the quality core (NVDA, MSFT, COST, V, MA) funded by 30% shorts in the weakest names (F, CCL, KSS). Net exposure 100%, gross 160%: a long book with a short overlay.',
                           'Daily rebalance, gross of costs and borrow; rebased at ' + common + ' vs SPY and QQQ — read as an upper bound.'],
                          'Backtest: months to multi-year (since 2025); live sleeves from 2026-12-21')
        anc_html = ('<div class="card sub"><h2>Long/short desk anchors — illustrative backtest</h2>'
                    + anc_brief +
                    '<p class="desc">From the 21 Dec desk proposal. Baskets are illustrative — edit <code>memory/desk_anchors/config.json</code>.</p>'
                    + anc_chart +
                    '<div class="tablewrap"><table><thead><tr><th>Anchor</th><th>Window</th><th class="num">Total</th><th class="num">CAGR</th><th class="num">Max DD</th><th class="num">Vol</th><th class="num">Sharpe</th><th class="num">Beta SPY</th><th class="num">SPY</th></tr></thead>'
                    '<tbody>' + rows_html + '</tbody></table></div>'
                    '<div class="note">A1 is short the neocloud/leveraged-capex basket — this is where the design risk lives (short squeeze/crowding); A2/A3 carry market beta, not market-neutral.</div></div>')
    else:
        anc_html = '<div class="card sub"><h2>Long/short desk anchors</h2><div class="empty">backtest not built yet</div></div>'
    ancp = load(ANCHORS_PAPER)
    if ancp and ancp.get("anchors"):
        pr = ""
        for nm, a in ancp["anchors"].items():
            rows = a.get("rows") or []
            last = rows[-1] if rows else {}
            pr += ('<tr><td>' + html.escape(str(a.get("label") or nm)) + '</td><td class="note">' + html.escape(str((rows[0] if rows else {}).get("date") or ancp.get("start"))) + ' &rarr; '
                   + html.escape(str(last.get("date", ""))) + '</td>'
                   + '<td class="num">' + format(a.get("equity", 0), ",.2f") + '</td>'
                   + '<td class="num ' + cls(a.get("ret_pct")) + '">' + pct(a.get("ret_pct")) + '</td>'
                   + '<td class="num ' + cls(ancp.get("spy_ret_pct")) + '">' + pct(ancp.get("spy_ret_pct")) + '</td>'
                   + '<td class="num">' + str(len(rows)) + '</td></tr>')
        anc_html += ('<div class="card sub"><h2>Long/short desk anchors &mdash; paper book (forward, 10k each)</h2>'
                     '<p class="desc">Forward paper from ' + html.escape(str(ancp.get("start"))) + ': same baskets and daily rebalance as the backtest above, marked on daily closes (memory/desk_anchors/paper.json, updated each refresh). No costs or borrow, same as the backtest.</p>'
                     '<div class="tablewrap"><table><thead><tr><th>Anchor</th><th>Window</th><th class="num">Equity</th><th class="num">Paper P&amp;L</th><th class="num">SPY same window</th><th class="num">Marks</th></tr></thead><tbody>'
                     + pr + '</tbody></table></div></div>')

    # ---- theme block
    if t_eq:
        t_desc = "Daily marks from " + t_eq[0][0] + " · hedged (40% QQQ short) sleeve · benchmark SMH."
        t_chart = pair_charts([
            dict(name="Theme paper", color=ROYAL, pts=pct_series(t_eq, tmeta.get("base"))),
            dict(name="SMH", color=SOL_C, pts=norm_bench(bm.get("smh", []), t_eq[0][0], [d for d, _ in t_eq]), dash=True),
            dict(name="SPY", color=SPY_C, pts=norm_bench(bm.get("spy", []), t_eq[0][0], [d for d, _ in t_eq]), dash=True),
        ], [
            dict(name="Theme paper", color=ROYAL, pts=abs_from_pct(pct_series(t_eq, tmeta.get("base")), tmeta.get("base") or 0)),
            dict(name="SMH", color=SOL_C, pts=bench_abs(bm.get("smh", []), t_eq[0][0], [d for d, _ in t_eq], tmeta.get("base") or 0), dash=True),
            dict(name="SPY", color=SPY_C, pts=bench_abs(bm.get("spy", []), t_eq[0][0], [d for d, _ in t_eq], tmeta.get("base") or 0), dash=True),
        ], tmeta.get("base") or 0)
        t_body = (t_desc + '</p>' + t_chart + stat_chips(tst, "SMH " + pct(t_smh) + " · SPY " + pct(t_spy)))
    else:
        cfg = tmeta.get("cfg") or {}
        longs = ", ".join("%s %.0f%%" % (k, v * 100) for k, v in (cfg.get("longs") or {}).items())
        hedge = cfg.get("hedge") or {}
        t_chart = ""
        t_body = ('<p class="desc">Starts ' + str(tmeta.get("start_date") or "—") + ' · ' + (D + format(tmeta.get("base") or 0, ",.0f"))
                  + ' paper capital · first mark lands after the next US close.</p>'
                  '<div class="note">Config: long ' + html.escape(longs) + ' · short ' + html.escape(str(hedge.get("ticker", "")))
                  + ' ' + format((hedge.get("short_notional") or 0) * 100, ".0f") + '% notional · benchmark ' + html.escape(str(cfg.get("bench", "—"))) + '.</div>')

    # ---- desk long/short paper sleeves ($10k each) ----
    desk_html = ""
    if desk and desk.get("sleeves"):
        cols = [ROYAL, "#b45309", "#0f766e"]
        dsers, dabs = [], []
        for i, sl in enumerate(desk["sleeves"]):
            dl = sl.get("daily") or []
            if not dl:
                continue
            base = desk.get("per_sleeve") or 10000.0
            nm = sl["label"].split()[0] + " " + " ".join(sl["label"].split()[1:4])
            dsers.append(dict(name=nm, color=cols[i % len(cols)], pts=[(d, (v / base - 1) * 100) for d, v in dl]))
            dabs.append(dict(name=nm, color=cols[i % len(cols)], pts=[(d, v) for d, v in dl]))
        dates = sorted(set(d for x in dsers for d, _ in x["pts"]))
        if dates:
            dsers.append(dict(name="SPY", color=SPY_C, dash=True, pts=norm_bench(bm.get("spy", []), dates[0], dates)))
            dsers.append(dict(name="SMH", color=SOL_C, dash=True, pts=norm_bench(bm.get("smh", []), dates[0], dates)))
            dabs.append(dict(name="SPY", color=SPY_C, dash=True, pts=bench_abs(bm.get("spy", []), dates[0], dates, desk.get("per_sleeve") or 10000.0)))
            dabs.append(dict(name="SMH", color=SOL_C, dash=True, pts=bench_abs(bm.get("smh", []), dates[0], dates, desk.get("per_sleeve") or 10000.0)))
        rows_html = ""
        for sl in desk["sleeves"]:
            lg = ", ".join("%s %.0f%%" % (k, v * 100) for k, v in sl.get("longs", {}).items())
            sh = ", ".join("%s %.0f%%" % (k, v * 100) for k, v in sl.get("shorts", {}).items())
            dl = sl.get("daily") or []
            eq = dl[-1][1] if dl else (desk.get("per_sleeve") or 0)
            tot = (eq / (desk.get("per_sleeve") or 10000.0) - 1) * 100 if dl else 0.0
            rows_html += ('<tr><td>' + html.escape(sl["label"]) + '</td><td class="note">long ' + html.escape(lg)
                          + ' (gross ' + format(sl.get("long_gross", 1), ".1f") + 'x) · short ' + html.escape(sh)
                          + ' (gross ' + format(sl.get("short_gross", 0.5), ".1f") + 'x)</td>'
                          '<td class="num ' + cls(tot) + '">' + pct(tot) + '</td>'
                          '<td class="num">' + money0(eq) + '</td></tr>')
        desk_brief = brief("Three desk baskets, $10k each: A1 chips vs neoclouds, A2 quality vs junk, A3 130/30 core.",
                           ["A1: long the strong semis (NVDA, TSM, AVGO, ASML) vs short the weaker, ATM-funded neoclouds (CRWV, BRUN, NBIS, APLD). The long side is the durable cash-flow winner; the short side is who needs the capital market to keep spending.",
                            "A2: long V, MA, COST, MSFT vs short M, KSS, BBWI.",
                            "A3 130/30: 130% long the quality core, 30% short the weakest names — net 100% long, gross 160%.",
                            "Daily marks from " + str(desk.get("start")) + ", gross of costs and borrow; compared with SPY and SMH."],
                           "Swing / medium-term — weeks to months")
        desk_html = ('<div class="card"><h2>Thematic long/short desk — paper sleeves ($10k each)</h2>'
                     + desk_brief
                     + pair_charts(dsers, dabs, desk.get("per_sleeve") or 10000.0)
                     + '<div class="tablewrap"><table><thead><tr><th>Sleeve</th><th>Legs</th><th class="num">Total</th><th class="num">Equity</th></tr></thead>'
                     '<tbody>' + rows_html + '</tbody></table></div></div>')
    # ---- neutral sleeves + regime overlay (split: equity / crypto) ----
    neu = load(NEUTRAL)
    neu_eq_html = ""
    neu_cr_html = ""
    if neu:
        s1 = neu.get("s1_carry")
        s1e = neu.get("s1_carry_eth")
        cp = neu.get("crypto_pair_eth_btc")
        pairs = neu.get("s2_pairs") or {}
        s4 = neu.get("s4_smh_qqq")
        s3 = neu.get("s3_quality_neutral")
        s5 = neu.get("s5_lowvol_mom")
        eq_items = []
        if pairs:
            bestp = max(pairs.values(), key=lambda v: v.get("sharpe", 0))
            eq_items.append(("S2 " + bestp.get("pair", ""), bestp, ROYAL))
        if s4:
            eq_items.append(("S4 SMH/QQQ", s4, "#b45309"))
        if s3:
            eq_items.append(("S3 qual/junk", s3, "#0f766e"))
        if s5:
            eq_items.append(("S5 lv-mom", s5, "#be185d"))
        cr_items = []
        if s1:
            cr_items.append(("S1 BTC carry", s1, "#12306b"))
        if s1e:
            cr_items.append(("S1 ETH carry", s1e, "#1b4b8f"))
        if cp:
            cr_items.append(("C-ETH/BTC", cp, "#7c3aed"))

        def note_for(nm, st):
            if nm.startswith("S1 BTC"):
                return "avg funding %.2f%%/yr" % st.get("avg_annual", 0)
            if nm.startswith("S1 ETH"):
                return "avg funding %.2f%%/yr" % st.get("avg_annual", 0)
            if nm.startswith("S2"):
                return str(st.get("trades", 0)) + " round trips, z>1.5 in / <0.5 out (best of 3 pairs). Hedge strength differs: MSI/NVDA beta 0.03 = no hedge (single-stock), AVGO/NVDA 0.36, TSM/NVDA 0.58"
            if nm.startswith("S4"):
                return "long SMH, short beta x QQQ (60d rolling beta)"
            if nm.startswith("S3"):
                return "long V/MA/COST/MSFT vs M/KSS/BBWI, SPY beta hedged (60d)"
            if nm.startswith("C-"):
                return str(st.get("trades", 0)) + " round trips, z>1.5 in / <0.5 out"
            if nm.startswith("S5"):
                return "49-name universe, 10 long / 10 short, 21d rebalance (factor-neutral, not market-neutral)"
            return ""

        def neutral_card(items, accent, title, brief_html, bench_key, bench_lbl):
            if not items:
                return ""
            common = max(x[1]["weekly"][0][0] for x in items)
            series, rows_html = [], ""
            pv = {}
            for pr in ((pap or {}).get("rows") or []):
                for k, v in (pr.get("sleeves") or {}).items():
                    pv.setdefault(k, []).append((pr.get("date"), v))

            def pkey(nm):
                for pre, k in (("S2", "S2 MSI/NVDA pair"), ("S4", "S4 SMH/QQQ beta"), ("S3", "S3 quality neutral"),
                               ("S5", "S5 lowvol+mom equity"), ("C-", "Crypto ETH/BTC pair"), ("S1", nm)):
                    if nm.startswith(pre):
                        return k
                return nm

            for nm, st, col in items:
                ps = pv.get(pkey(nm)) or []
                ppct = (ps[-1][1] / 10000.0 * 100) if ps else None
                wk = [(d, v) for d, v in st["weekly"] if d >= common]
                if not wk:
                    continue
                base = wk[0][1]
                pts_ = [(d, (v / base - 1) * 100) for d, v in wk]
                pf_ = None
                if ps:
                    anch = str((pap or {}).get("start") or "2026-12-21")
                    al = (((pap or {}).get("allocations") or {}).get(pkey(nm))) or 10000.0
                    bt_ = [x for x in pts_ if x[0] <= anch]
                    ex_ = [(d, bt_[-1][1] + v / al * 100) for d, v in ps if d > anch] if bt_ else []
                    if ex_:
                        pts_, pf_ = bt_ + ex_, anch
                series.append(dict(name=nm, color=col, pts=pts_, paper_from=pf_))
                rows_html += ('<tr><td>' + html.escape(nm) + '</td><td class="note">' + st.get("start", "") + ' → ' + st.get("end", "") + '</td>'
                              '<td class="num ' + cls(st.get("total")) + '">' + pct(st.get("total")) + '</td>'
                              '<td class="num ' + cls(st.get("total")) + '">' + (("+" if (st.get("total") or 0) >= 0 else "-") + "$" + format(abs(10000 * (st.get("total") or 0) / 100), ",.0f")) + '</td>'
                              '<td class="num ' + cls(ppct) + '">' + pct(ppct) + '</td>'
                              '<td class="num ' + cls(st.get("cagr")) + '">' + pct(st.get("cagr")) + '</td>'
                              '<td class="num neg">' + pct(st.get("mdd")) + '</td>'
                              '<td class="num">' + pct(st.get("vol"), 1) + '</td>'
                              '<td class="num">' + format(st.get("sharpe", 0), ".2f") + '</td><td class="note">' + html.escape(note_for(nm, st)) + '</td></tr>')
            all_dates = sorted(set(d for x in series for d, _ in x["pts"]))
            series.append(dict(name=bench_lbl, color=BTC_C if bench_key == "btc" else SPY_C, dash=True,
                               pts=norm_bench(bm.get(bench_key, []), common, all_dates)))
            absx = [dict(name=x["name"], color=x["color"], pts=abs_from_pct(x["pts"], 100), dash=x.get("dash"), paper_from=x.get("paper_from")) for x in series]
            return ('<div class="card" style="border-left:6px solid ' + accent + '"><h2>' + title + '</h2>'
                    + brief_html +
                    '<p class="desc">Backtest stats plus the forward paper book from ' + str((pap or {}).get("start", "—")) + ' ($10k per sleeve, daily closing marks; Paper P&amp;L = latest mark, — if no mark yet). Charts: dim line = backtest, <b style="color:#b45309">amber = forward paper</b> (simulated $10k per sleeve, from the paper start marked by the dashed line). Daily closes; pair sleeve gross of costs and borrow. All curves rebased at ' + str(common) + '.</p>'
                    + pair_charts(series, absx, 100)
                    + '<div class="tablewrap"><table><thead><tr><th>Sleeve</th><th>Window</th><th class="num">Total</th><th class="num">P&amp;L on $10k</th><th class="num">Paper P&amp;L</th><th class="num">CAGR</th><th class="num">Max DD</th><th class="num">Vol</th><th class="num">Sharpe</th><th>Note</th></tr></thead><tbody>'
                    + rows_html + '</tbody></table></div></div>')

        brief_eq_neu = brief('market-neutral equity sleeves — pairs and beta-hedged factor (each $10k in the paper book).',
                             ['In plain English — S2: relative-value pairs on AI hardware (days) · S3: quality vs junk, market-hedged (months) · S4: semis vs index, beta-matched, still directional (weeks-months) · S5: low-vol + momentum long/short on 49 large caps (months).',
                              'S2 pairs (catch-up within AI hardware): spread = log A - beta*log B, 60d rolling beta; z vs its 30d mean/sd; enter |z|>1.5, exit |z|<0.5. Cheap = z < -1.5 (long A), expensive = z > +1.5 (short A). Card shows the best of AVGO/NVDA, TSM/NVDA, MSI/NVDA — the other two lost money, and MSI/NVDA has beta 0.03 so it is a single-stock trade, not a hedge.',
                              'S3 quality vs junk (own good companies, borrow bad, cancel the market): long V/MA/COST/MSFT, short M/KSS/BBWI, 50/50, then hedge the SPY beta (60d).',
                              'S4 SMH/QQQ (bet semis beat the index): long SMH, short beta x QQQ — beta-matched, not dollar-matched (60d rolling beta, adjusted daily). Still directional, not low risk.',
                              'S5 low-vol + momentum: 49 names, 10 long / 10 short, 21d rebalance. Kill: 2% book drawdown in 30 days pauses the book.',
                              'Neutral = net exposure ~0, NOT low risk: drawdowns run -21% to -33%.'],
                             'S2 days · S3 months · S4 weeks-months · S5 months')
        brief_cr_neu = brief('market-neutral crypto sleeves — funding carry and ETH/BTC pairs (each $10k in the paper book).',
                             ['S1 carry: long spot / short perp, exit if funding < 0 or basis > 1%.',
                              'Crypto ETH/BTC pairs: z > 1.5 in, z < 0.5 out. Kill: 2% book drawdown in 30 days pauses the book.'],
                             'S1 days-weeks · ETH/BTC days')
        pap = load(NEUTRAL_PAPER) or {}
        prows = pap.get("rows") or []
        peq = prows[-1]["equity"] if prows else pap.get("capital")
        alloc = pap.get("allocations") or {}
        cash = (pap.get("capital") or 0) - sum(alloc.values())
        pnote = ('<div class="note"><b>Neutral paper (sim, ' + money0(pap.get("capital")) + ' from ' + str(pap.get("start", "—")) + ', $10k per sleeve):</b> equity ' + money0(peq) +
                 ' · ' + str(len(prows)) + ' marks' +
                 (' · unallocated cash <b>' + money0(cash) + '</b> (not yet assigned to a sleeve)' if cash and abs(cash) > 0.5 else '') + '</div>') if pap else ''

        rgh = ""
        rg = neu.get("regime")
        if rg:
            sw, stt = rg["switched"], rg["static"]
            rg_chart = svg_lines([
                dict(name="Regime 60/40", color=ROYAL, pts=[(d, (v / sw["weekly"][0][1] - 1) * 100) for d, v in sw["weekly"]]),
                dict(name="Static 60/40", color=SPY_C, pts=[(d, (v / stt["weekly"][0][1] - 1) * 100) for d, v in stt["weekly"]], dash=True),
            ])
            rgh = ('<div class="card"><h2>Regime overlay — 60/40 with exposure scalar</h2>'
                   '<p class="desc">Equity regime switch applied to a 60/40 stock/bond book: exposure scalar 1.0x (R1), 0.5x (R2), 0.2x (R3).</p>' + rg_chart +
                   '<div class="chips">' + chip("Current regime", rg.get("current_label", "—"), "") + chip("Scalar", {"R1": "1.0x", "R2": "0.5x", "R3": "0.2x"}.get(rg.get("current_regime"), "—")) +
                   chip("Switched total", pct(sw.get("total")), cls(sw.get("total"))) + chip("Static 60/40", pct(stt.get("total")), cls(stt.get("total"))) +
                   chip("Switched max DD", pct(sw.get("mdd"), 1), "neg") + chip("Static max DD", pct(stt.get("mdd"), 1), "neg") + '</div>'
                   '<div class="note">' + html.escape(rg.get("rule", "")) + ' · as of ' + str(rg.get("last_date", "")) + '</div>'
                   '<table><thead><tr><th>Regime</th><th>Signal</th><th class="num">Exposure scalar</th><th>Book action</th></tr></thead><tbody>'
                   '<tr><td>R1 Risk-On</td><td>SPY &gt; 200d MA, vol &lt; 85th pct</td><td class="num">1.0x</td><td class="note">Theme gross at plan, 130/30 &amp; pairs on, carry on</td></tr>'
                   '<tr><td>R2 Risk-Off</td><td>SPY &lt; 200d MA</td><td class="num">0.5x</td><td class="note">Trim long legs, neutral sleeves only new risk</td></tr>'
                   '<tr><td>R3 Crisis</td><td>20d vol &gt; 85th pct (2y)</td><td class="num">0.2x</td><td class="note">Kill carry first, then pairs; cash + SHV</td></tr>'
                   '</tbody></table></div>')
        crgh = ""
        crg = neu.get("crypto_regime")
        if crg:
            csw, cstt = crg["switched"], crg["static"]
            crg_chart = svg_lines([
                dict(name="Regime", color="#12306b", pts=[(d, (v / csw["weekly"][0][1] - 1) * 100) for d, v in csw["weekly"]]),
                dict(name="BTC", color=BTC_C, pts=[(d, (v / cstt["weekly"][0][1] - 1) * 100) for d, v in cstt["weekly"]], dash=True),
            ])
            crgh = ('<div class="card"><h2>Crypto regime — BTC with exposure scalar</h2>'
                    '<p class="desc">Crypto regime switch applied to a BTC book: exposure scalar 1.0x (R1), 0.5x (R2), 0.2x (R3).</p>' + crg_chart +
                    '<div class="chips">' + chip("Crypto regime", crg.get("current_label", "—"), "") + chip("Scalar", {"R1": "1.0x", "R2": "0.5x", "R3": "0.2x"}.get(crg.get("current_regime"), "—")) +
                    chip("Switched total", pct(csw.get("total")), cls(csw.get("total"))) + chip("BTC hold", pct(cstt.get("total")), cls(cstt.get("total"))) +
                    chip("Switched max DD", pct(csw.get("mdd"), 1), "neg") + chip("BTC max DD", pct(cstt.get("mdd"), 1), "neg") + '</div>'
                    '<div class="note">' + html.escape(crg.get("rule", "")) + ' · as of ' + str(crg.get("last_date", "")) + '</div></div>')
        # ---- concentration & cost audit (Hz 2026-12-25: "narrow the basket, concentrate, just long?") ----
        neu_audit_html = ""
        _aud = load(WS / "memory/neutral/concentration.json") or {}
        _arows = _aud.get("rows") or []
        if _arows:
            def _af(x, suf="", dg=2):
                if x is None:
                    return "—"
                return format(x, "." + str(dg) + "f") + suf
            _nm_map = {"s1_carry": "S1 BTC carry", "s1_carry_eth": "S1 ETH carry",
                       "s3_quality_neutral": "S3 qual/junk", "s4_smh_qqq": "S4 SMH/QQQ",
                       "s5_lowvol_mom": "S5 lv-mom", "crypto_pair_eth_btc": "C-ETH/BTC"}
            _h = ""
            for _r in _arows:
                _n = str(_r.get("sleeve", ""))
                _n = _nm_map.get(_n, _n.replace("s2_pairs/", "S2 "))
                _h += ('<tr><td>' + html.escape(_n) + '</td><td class="num">' + _af(_r.get("names"), "", 0) + '</td>'
                       '<td class="num">' + _af(_r.get("eff_n"), "", 1) + '</td>'
                       '<td class="num">' + _af(_r.get("beta_spy"), "", 3) + '</td>'
                       '<td class="num">' + _af(_r.get("beta_t"), "", 2) + '</td>'
                       '<td class="num">' + _af(_r.get("turnover_yr"), "/yr", 1) + '</td>'
                       '<td class="num neg">' + _af(_r.get("cost_drag_pct"), "%", 2) + '</td>'
                       '<td class="num ' + cls(_r.get("cagr")) + '">' + _af(_r.get("cagr"), "%", 2) + '</td>'
                       '<td class="num ' + cls(_r.get("net_cagr")) + '">' + _af(_r.get("net_cagr"), "%", 2) + '</td>'
                       '<td class="num">' + _af(_r.get("net_sharpe"), "", 2) + '</td>'
                       '<td class="num">' + _af(_r.get("net_sharpe_6m"), "", 2) + '</td>'
                       '<td class="num ' + ("neg" if str(_r.get("kill_rule")) == "KILL" else "") + '">' + html.escape(str(_r.get("kill_rule") or "—")) + '</td>'
                       '<td class="note">' + html.escape(str(_r.get("turnover_source") or "")) + '</td></tr>')
            neu_audit_html = ('<div class="card" style="border-left:6px solid #0f766e"><h2>Concentration &amp; cost audit — neutral sleeves</h2>'
                              '<p class="desc">Effective N = 1/Σw² over the names held (equal-weighted). Beta vs SPY from daily returns of the backtest series. Cost drag = annual turnover × one-way cost (5 bp equity / 10 bp crypto; factor baskets assume 15× turnover/yr — marked "assumed"); Net CAGR = gross CAGR − drag (first-order, deliberately conservative). Beta t = t-stat of the SPY beta (|t| &gt; 2 = not noise). 6m net Sharpe = trailing 6-month Sharpe after drag; Kill rule &lt; 0.50 flags review (pre-registered). Generated ' + html.escape(str(_aud.get("generated", ""))) + ' by concentration_audit.py. The sleeve backtests are gross of costs and borrow — this card is the haircut.</p>'
                              '<div class="tablewrap"><table><thead><tr><th>Sleeve</th><th class="num">Names</th><th class="num">Eff. N</th><th class="num">Beta vs SPY</th><th class="num">Beta t</th><th class="num">Turnover</th><th class="num">Cost drag</th><th class="num">Gross CAGR</th><th class="num">Net CAGR</th><th class="num">Net Sharpe</th><th class="num">6m net Sharpe</th><th class="num">Kill rule</th><th>Basis</th></tr></thead><tbody>'
                              + _h + '</tbody></table></div></div>')
        # ---- weight-velocity tracker (Hz 2026-12-26) — own tab "Current Portfolio", after Crypto ----
        try:
            from weight_velocity_card import weight_velocity_html
            _wv_html = weight_velocity_html()
        except Exception:
            _wv_html = ""
        _cp_html = _wv_html or ('<div class="card"><h2>Current Portfolio</h2>'
                                '<p class="desc">No weight-velocity data yet — run <code>weight_velocity.py</code>.</p></div>')
        neu_audit_pane = ('<div class="card"><h2>What this tab is — concentration &amp; cost</h2>'
                          '<p class="desc">Whether "narrow the basket" can work depends on three measured things: how many independent names a sleeve really holds (<b>effective N</b> = 1/Σw²), how much market beta it still carries (<b>beta vs SPY</b>, daily returns of the backtest series), and the <b>trading cost haircut</b> — the sleeve backtests are gross of costs and borrow. Cost drag = annual turnover × one-way cost (5 bp equity / 10 bp crypto; factor baskets assume 15× turnover/yr, marked "assumed"); net CAGR = gross CAGR − drag (first-order, deliberately conservative). Built by <code>concentration_audit.py</code> → <code>memory/neutral/concentration.json</code>.</p></div>'
                          + neu_audit_html)
        if not neu_audit_html:
            neu_audit_pane = ('<div class="card"><h2>Concentration &amp; cost</h2>'
                              '<p class="desc">No audit data yet — run <code>concentration_audit.py</code>.</p></div>')
        # ---- conviction ledger + IC tracker (Hz 2026-12-25) ----
        _cvl = load(WS / "memory/conviction/ledger.json") or {}
        _ic = load(WS / "memory/conviction/ic.json") or {}
        _ents = _cvl.get("entries") or []
        _cf = lambda x, suf="", dg=2: ("—" if x is None else format(x, "." + str(dg) + "f") + suf)
        _crows = ""
        for _e in _ents:
            _crows += ('<tr><td>' + html.escape(str(_e.get("ticker", ""))) + '</td>'
                       '<td>' + html.escape(str(_e.get("direction", ""))) + '</td>'
                       '<td>' + html.escape(str(_e.get("conviction", ""))) + '</td>'
                       '<td class="note">' + html.escape(str(_e.get("entry_date", ""))) + '</td>'
                       '<td class="num">' + html.escape(str(_e.get("entry", "—"))) + '</td>'
                       '<td class="num ' + cls(_e.get("fwd_ret_pct")) + '">' + _cf(_e.get("fwd_ret_pct"), "%", 2) + '</td>'
                       '<td class="num ' + cls(_e.get("excess_pct")) + '">' + _cf(_e.get("excess_pct"), "%", 2) + '</td>'
                       '<td class="note">' + html.escape(str(_e.get("thesis", ""))[:90]) + '</td></tr>')
        if not _crows:
            _crows = '<tr><td colspan="8" class="note">No conviction entries yet — add one with <code>python3 conviction_ledger.py add --ticker ... --thesis ...</code> then run <code>conviction_ledger.py mark</code>.</td></tr>'
        # conviction vs neutral vs SPY line — renders once the ledger has at least one entry
        _bk = load(WS / "memory/conviction/book.json") or {}
        _bs = _bk.get("series") or {}
        _cchart = ""
        if _bk.get("n") and _bs.get("conviction"):
            _cs = [dict(name="Conviction book", color="#8b1f52", pts=[tuple(x) for x in _bs["conviction"]]),
                   dict(name="SPY", color=SPY_C, pts=[tuple(x) for x in (_bs.get("spy") or [])], dash=True)]
            if _bs.get("neutral"):
                _cs.append(dict(name="Neutral sleeves", color="#0f766e", pts=[tuple(x) for x in _bs["neutral"]]))
            _cchart = ('<div class="chartlabel">Conviction book vs SPY vs neutral sleeves — indexed to 100 at the first entry</div>' + svg_lines(_cs))
        _icv = _ic.get("verdict") or "no data"
        _icn = _ic.get("n", 0)
        _ics = _ic.get("spearman_ic")
        neu_audit_pane += ('<div class="card"><h2>Conviction ledger &amp; IC tracker</h2>'
                           '<p class="desc">The conviction book the concentration question needs: each high-conviction idea is logged at entry (thesis, catalyst, kill criteria, horizon) and marked forward against SPY by <code>conviction_ledger.py</code>. <b>IC</b> = Spearman rank correlation between conviction rank (high=2 / medium=1 / low=0) and forward excess return over the horizon; it needs at least 4 closed entries. Current IC: <b>' + html.escape(str(_ics if _ics is not None else "—")) + '</b> (n=' + str(_icn) + ') — ' + html.escape(str(_icv)) + '.</p>'
                           + _cchart +
                           '<div class="tablewrap"><table><thead><tr><th>Ticker</th><th>Dir</th><th>Conviction</th><th>Entry date</th><th class="num">Entry</th><th class="num">Fwd ret</th><th class="num">Excess vs SPY</th><th>Thesis</th></tr></thead><tbody>'
                           + _crows + '</tbody></table></div></div>')
        # ---- tail risk, alpha rule, crowding (Hz 2026-12-25: heavy right tails + 2027 fishing spots) ----
        _TL = load(WS / "memory/neutral/tail.json") or {}
        _AL = load(WS / "memory/conviction/alpha.json") or {}
        _CRW = load(WS / "memory/conviction/crowding.json") or {}

        def _vbars(labels, vals, unit="%", width=940, height=210):
            if not vals:
                return '<div class="empty">no data yet</div>'
            W, H = width, height
            L, R, T, B = 58, 14, 20, 30
            pw, ph = W - L - R, H - T - B
            lo, hi = min(0.0, min(vals)), max(0.0, max(vals))
            sp = (hi - lo) or 1.0
            hi += sp * 0.20; lo -= sp * 0.10

            def Y(v):
                return T + (hi - v) / (hi - lo) * ph
            out = ['<svg viewBox="0 0 %d %d" class="chart" preserveAspectRatio="xMidYMid meet">' % (W, H)]
            for i in range(3):
                v = lo + (hi - lo) * i / 2
                out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="grid"/>' % (L, Y(v), W - R, Y(v)))
                out.append('<text x="%d" y="%.1f" class="ax" text-anchor="end">%s%s</text>' % (L - 6, Y(v) + 4, format(v, ".0f"), unit))
            out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="zero"/>' % (L, Y(0), W - R, Y(0)))
            bw = pw / max(len(vals), 1) * 0.56
            for i, (lab, v) in enumerate(zip(labels, vals)):
                cx = L + pw * (i + 0.5) / len(vals)
                y, y0 = Y(v), Y(0)
                col = "#16a34a" if v >= 0 else "#dc2626"
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="2"><title>%s %s%s</title></rect>'
                           % (cx - bw / 2, min(y, y0), bw, max(abs(y - y0), 1), col, html.escape(str(lab)), format(v, ".2f"), unit))
                ty = y - 5 if v >= 0 else y + 13
                out.append('<text x="%.1f" y="%.1f" class="ax" text-anchor="middle">%s%s</text>' % (cx, ty, format(v, ".2f"), unit))
                out.append('<text x="%.1f" y="%d" class="ax" text-anchor="middle">%s</text>' % (cx, H - 6, html.escape(str(lab))))
            out.append('</svg>')
            return "".join(out)

        def _hist(bins, marker, unit="%", width=940, height=200):
            if not bins:
                return '<div class="empty">no data yet</div>'
            W, H = width, height
            L, R, T, B = 58, 14, 18, 42
            pw, ph = W - L - R, H - T - B
            x0, x1 = bins[0]["lo"], bins[-1]["hi"]
            nmax = max(b["n"] for b in bins) or 1

            def X(v):
                return L + (v - x0) / ((x1 - x0) or 1) * pw

            def Y(n):
                return T + (1 - n / nmax) * ph
            out = ['<svg viewBox="0 0 %d %d" class="chart" preserveAspectRatio="xMidYMid meet">' % (W, H)]
            for i in range(3):
                nv = nmax * i / 2
                out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" class="grid"/>' % (L, Y(nv), W - R, Y(nv)))
                out.append('<text x="%d" y="%.1f" class="ax" text-anchor="end">%s</text>' % (L - 6, Y(nv) + 4, format(nv, ".0f")))
            bw = pw / len(bins) * 0.9
            for b in bins:
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#9ca3af" rx="1"><title>%s%s to %s%s: %s baskets</title></rect>'
                           % (X(b["lo"]) + (pw / len(bins) - bw) / 2, Y(b["n"]), bw, max(T + ph - Y(b["n"]), 1), format(b["lo"], ".0f"), unit, format(b["hi"], ".0f"), unit, b["n"]))
            if marker is not None:
                mx = X(marker)
                out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#8b1f52" stroke-width="2" stroke-dasharray="5 4"/>' % (mx, T, mx, T + ph))
                out.append('<text x="%.1f" y="%d" class="ax" text-anchor="middle" fill="#8b1f52">SPY %s%s</text>' % (mx, T - 4, format(marker, ".1f"), unit))
            for i in range(0, len(bins), 4):
                out.append('<text x="%.1f" y="%d" class="ax" text-anchor="middle">%s%s</text>' % (X(bins[i]["lo"]), H - 10, format(bins[i]["lo"], ".0f"), unit))
            out.append('</svg>')
            return "".join(out)

        _tp = _TL.get("temporal") or {}
        _cs = _TL.get("cross_section") or {}
        _tail_html = ('<div class="sectitle cn">Tail risk, alpha rule &amp; crowding — what concentration actually requires</div>')
        if _tp:
            _mb = _tp.get("miss_best") or []
            _ch1 = _vbars(["none" if not m["miss"] else "miss %d" % m["miss"] for m in _mb],
                          [m["cagr_pct"] for m in _mb])
            _rows_cs = ""
            for r in (_cs.get("rows") or []):
                _rows_cs += ('<tr><td class="num">%d</td><td class="num">%s</td><td class="num">%s</td><td class="num">%s</td>'
                             '<td class="num">%s</td><td class="num">%s%%</td></tr>'
                             % (r["n"], format(r["median_pct"], ".1f"), format(r["p25_pct"], ".1f"), format(r["p75_pct"], ".1f"),
                                format(r["p10_pct"], ".1f") + " to " + format(r["p90_pct"], ".1f"), format(r["beat_spy_pct"], ".0f")))
            _ch2 = _hist(_cs.get("hist_n5") or [], _cs.get("spy_cagr_pct"))
            _tail_html += ('<div class="card" style="border-left:6px solid #8b1f52"><h2>Tail dependence — the few days and the few names that pay for everything</h2>'
                           '<p class="desc"><b>What this is.</b> Individual stocks and single days carry very heavy right tails: the comment Hz sent '
                           '(Bessembinder 2018) says ~4% of US listings produced all net wealth creation above T-bills since 1926. '
                           '<b>Why it matters here.</b> If you concentrate, you are choosing to bet on a handful of observations, so you need to be able to identify them. '
                           'This card measures both halves on our own SPY 5-year closes.</p>'
                           '<div class="chartlabel">Temporal: SPY CAGR if the best N days of the last 5 years were missed (close-to-close, ' + str(_tp.get("start")) + ' to ' + str(_tp.get("end")) + ')</div>'
                           + _ch1 +
                           '<div class="chips">'
                           + chip("SPY 5y CAGR", format(_tp.get("cagr_pct"), ".2f") + "%", cls(_tp.get("cagr_pct")))
                           + chip("Total", format(_tp.get("total_pct"), ".1f") + "%", cls(_tp.get("total_pct")))
                           + chip("Half the net return", str(_tp.get("half_net_days")) + " days (" + format(_tp.get("half_net_pct_of_days") or 0, ".1f") + "% of days)", "")
                           + chip("Top 1% of days", str(_tp.get("top1pct_days")) + " days = " + format(_tp.get("top1pct_share_of_net_pct") or 0, ".0f") + "% of net", "")
                           + '</div>'
                           + '<div class="note">Reading: ' + str(_tp.get("days")) + ' trading days. Removing the best 10 days turns a ' + format(_tp.get("cagr_pct"), ".1f") + '% a year market into ' + format(next((m["cagr_pct"] for m in _mb if m["miss"] == 10), 0), ".2f") + '%; removing 20 makes it negative. Being out of the market on a handful of days is the whole difference — that is the timing version of the same tail.</div>')
            if _cs:
                _tail_html += ('<div class="chartlabel">Cross-sectional: ' + str(_cs.get("draws")) + ' random equal-weight 5-stock baskets drawn from ' + str(_cs.get("universe")) + ' names (grey histogram; dashed line = SPY ' + format(_cs.get("spy_cagr_pct"), ".1f") + '%)</div>'
                               + _ch2 +
                               '<div class="tablewrap"><table><thead><tr><th class="num">Basket size N</th><th class="num">Median CAGR</th><th class="num">P25</th><th class="num">P75</th><th class="num">P10 to P90</th><th class="num">Baskets beating SPY</th></tr></thead><tbody>'
                               + _rows_cs + '</tbody></table></div>'
                               '<div class="note"><b>Caveat, printed on purpose:</b> our universe is the ' + str(_cs.get("universe")) + ' names we cache — current listings only, so delisted losers are missing and the tail is already filtered in. That is why the median basket beats SPY in every row. These numbers are <b>survivorship-inflated and must not be cited</b> as evidence for or against the cross-sectional claim; the literature (Bessembinder) uses the full CRSP universe including delistings. What the table does show is how fast the spread narrows as N grows: at N=1 the P10-P90 range is ' + ((_cs.get("rows") or [{}])[0].get("p10_pct") if _cs.get("rows") else 0).__str__() + '% to ' + str((_cs.get("rows") or [{}])[0].get("p90_pct")) + '%, at N=20 it is ' + str((_cs.get("rows") or [{}])[-1].get("p10_pct")) + '% to ' + str((_cs.get("rows") or [{}])[-1].get("p90_pct")) + '%.</div>')
            _tail_html += '</div>'
        else:
            _tail_html += '<div class="card"><h2>Tail dependence</h2><p class="desc">No tail data yet — run <code>tail_study.py</code>.</p></div>'

        _rules = _AL.get("rules") or {}
        _cap = float(_AL.get("cap_pct") or 5.0)
        _used = float(_AL.get("alpha_used_pct") or 0)
        _al_status = _AL.get("status") or "no data"
        _tail_html += ('<div class="card" style="border-left:6px solid #8b1f52"><h2>Exposure vs alpha — the 5% rule</h2>'
                       '<p class="desc"><b>What this is.</b> A pre-registered rule so the book cannot claim an edge it did not earn: the core book is <b>exposure</b> and is judged against SPY/QQQ (beta first); '
                       '<b>alpha</b> may only be claimed for a sleeve capped at 5% of the book, and every name in it needs a written variant view (what the market believes vs what you believe) plus a kill criterion. '
                       'A name without a variant view is still allowed — it is simply counted as exposure and earns the market return, not a claim of skill.</p>'
                       '<div class="chips">' + chip("Rule status", str(_al_status), "neg" if _al_status == "FAIL" else "")
                       + chip("Alpha sleeve used", format(_used, ".1f") + "% of " + format(_cap, ".1f") + "% cap", "")
                       + chip("Alpha names", str(_AL.get("n_alpha", 0)), "")
                       + chip("Exposure names", str(_AL.get("n_exposure", 0)), "")
                       + '</div>'
                       '<div style="display:flex;align-items:center;gap:8px;margin:10px 0 6px">'
                       '<div style="flex:1;height:16px;background:#f1f2f4;border-radius:4px;overflow:hidden;border:1px solid #e5e7eb">'
                       '<div style="width:' + format(min(100.0, (_used / _cap * 100) if _cap else 0), ".1f") + '%;height:100%;background:#8b1f52"></div></div>'
                       '<span class="note" style="white-space:nowrap">' + format(_used, ".1f") + '% / ' + format(_cap, ".1f") + '% cap</span></div>'
                       '<div class="note">Flags: ' + (html.escape("; ".join(_AL.get("flags") or [])) or "none — nothing claims alpha yet") + '. '
                       'Ledger fields added for this rule: <code>variant_view</code>, <code>required_growth</code> (growth the price needs), <code>size_pct</code> (counts against the cap), <code>source</code> (where the idea came from). '
                       'Run <code>conviction_ledger.py alpha</code> after each change to refresh this check.</div>'
                       '</div>')

        _rows_cr = ""
        for _r in (_CRW.get("rows") or []):
            _flag = ("near high · needs variant view" if _r.get("needs_variant_view")
                     else ("near high" if _r.get("near_high") else ""))
            _rows_cr += ('<tr><td><b>' + html.escape(str(_r.get("ticker"))) + '</b></td>'
                         '<td class="note">' + html.escape(str(_r.get("bucket") or "")) + '</td>'
                         '<td class="note">' + html.escape(str(_r.get("source") or "")) + '</td>'
                         '<td class="num">' + ("—" if _r.get("last") is None else format(_r.get("last"), ".2f")) + '</td>'
                         '<td class="num">' + ("—" if _r.get("pct_from_high") is None else format(_r.get("pct_from_high"), ".1f") + "%") + '</td>'
                         '<td class="num">' + ("—" if _r.get("ret_1y_pct") is None else format(_r.get("ret_1y_pct"), ".1f") + "%") + '</td>'
                         '<td class="num">' + ("—" if _r.get("look_again") is None else "$" + format(_r.get("look_again"), ".0f")) + '</td>'
                         '<td class="note">' + html.escape(str(_r.get("why") or "")) + '</td>'
                         '<td class="num ' + ("neg" if _flag else "") + '">' + (_flag or "—") + '</td></tr>')
        if not _rows_cr:
            _rows_cr = '<tr><td colspan="9" class="note">No watchlist yet — add names to <code>memory/conviction/watchlist.json</code>.</td></tr>'
        _tail_html += ('<div class="card" style="border-left:6px solid #8b1f52"><h2>Crowding check &amp; research watchlist</h2>'
                       '<p class="desc"><b>What this is.</b> The names we are already watching, with the price half of the crowding check and the reason each is here. '
                       '<b>Why these names.</b> SHOP, APP, U and FTNT come from the 2027 Fishing Spots review (the article\'s themes, filtered by moat and by whether the price already needs a lot); '
                       'OSCR and BB are counters to watch, added by Hz on 2026-12-25 — OSCR because it passed the inflection test and carries subsidy optionality, BB with no thesis written yet.'
                       '<div class="note">Rule: ' + html.escape(str(_CRW.get("rule") or "near 52w high + widely promoted -> needs a pullback or a written variant view")) + '</div>'
                       '<div class="tablewrap"><table><thead><tr><th>Ticker</th><th>Bucket</th><th>Source</th><th class="num">Last</th><th class="num">From 52w high</th><th class="num">1y return</th><th class="num">Look again</th><th>Why it is on the list</th><th class="num">Crowding</th></tr></thead><tbody>'
                       + _rows_cr + '</tbody></table></div>'
                       '<div class="note">"Look again" is a review level from the note, not a target or a signal; crowding reads "near high" when the last close is within 5% of the 52-week high. '
                       + ("Price columns unavailable — the Yahoo fetch was throttled when the check last ran." if _CRW.get("n_priced", 0) == 0 else "Priced: " + str(_CRW.get("n_priced")) + " of " + str(_CRW.get("n_names")) + ".")
                       + '</div></div>')

        _src_rows, _by_src = "", {}
        for _e in (_ents or []):
            _s = (_e.get("source") or "").strip() or "unsourced"
            _b = _by_src.setdefault(_s, {"n": 0, "vv": 0, "ex": []})
            _b["n"] += 1
            _b["vv"] += 1 if (_e.get("variant_view") or "").strip() else 0
            if _e.get("excess_pct") is not None:
                _b["ex"].append(float(_e["excess_pct"]))
        for _s, _b in sorted(_by_src.items(), key=lambda kv: -kv[1]["n"]):
            _avg = (sum(_b["ex"]) / len(_b["ex"])) if _b["ex"] else None
            _src_rows += ('<tr><td>' + html.escape(_s) + '</td><td class="num">' + str(_b["n"]) + '</td><td class="num">' + str(_b["vv"]) + '</td>'
                          '<td class="num ' + cls(_avg) + '">' + ("—" if _avg is None else format(_avg, ".2f") + "%") + '</td></tr>')
        if not _src_rows:
            _src_rows = '<tr><td colspan="4" class="note">No entries yet — the attribution table fills in as conviction ideas are logged with --source.</td></tr>'
        _tail_html += ('<div class="card" style="border-left:6px solid #8b1f52"><h2>Source attribution — are our ideas any good by where they came from?</h2>'
                       '<p class="desc"><b>What this is.</b> The review\'s complaint was that our ideas come from public articles and screens, so they are consensus, not edge. '
                       'The fix is not to stop reading — it is to tag every idea by source (article, X, screen, own work) and compare results by source after 12 months. '
                       'This table is that comparison, computed from the conviction ledger\'s <code>source</code> and <code>variant_view</code> fields; it stays empty until ideas are logged.</p>'
                       '<div class="tablewrap"><table><thead><tr><th>Source</th><th class="num">Ideas</th><th class="num">With variant view</th><th class="num">Avg excess vs SPY</th></tr></thead><tbody>'
                       + _src_rows + '</tbody></table></div>'
                       '<div class="note">Judgement calls stay out: no Buffett/Lynch/Druckenmiller hats, no scores. The review itself flagged those as the weak part — rules and tags are the durable substitute.</div></div>')
        neu_audit_pane += _tail_html
        neu_eq_html = ('<div class="sectitle eq">Neutral sleeves — equity</div>' + pnote
                       + neutral_card(eq_items, ROYAL, "Delta-neutral / market-neutral equity sleeves — backtest + forward paper", brief_eq_neu, "spy", "SPY")
                       + rgh)
        neu_cr_html = ('<div class="sectitle cr">Neutral sleeves — crypto</div>'
                       + neutral_card(cr_items, "#12306b", "Delta-neutral crypto sleeves — backtest + forward paper", brief_cr_neu, "btc", "BTC")
                       + crgh)

    # ---- headline regimes + news ----
    rg0 = (neu_early or {}).get("regime") or {}
    crg0 = (neu_early or {}).get("crypto_regime") or {}
    sent = get_sentiment()
    md = load(MD_CACHE)

    iq = load(WS / "memory/market/intraday.json")
    iq_ts = None
    try:
        iq_ts = datetime.datetime.fromisoformat(str(iq.get("ts")))
        if iq_ts.tzinfo is None:
            iq_ts = iq_ts.replace(tzinfo=TZ)
        if abs((datetime.datetime.now(TZ) - iq_ts).total_seconds()) > 4 * 3600:
            iq = {}
    except Exception:
        iq = {}

    def mk_tape(pairs):
        parts = []
        for nm, pts in pairs:
            q = (iq.get("quotes") or {}).get(nm)
            if q and q.get("price"):
                last = q.get("price")
                chg = q.get("pct")
                cc = "pos" if (chg or 0) > 0 else ("neg" if (chg or 0) < 0 else "")
                ch = (' <span class="' + cc + '">' + ('+' if (chg or 0) > 0 else '') + format(chg, '.2f') + '%</span>') if chg is not None else ''
                val = format(last, ',.2f') if last >= 1000 else format(last, '.2f')
                parts.append('<span>' + nm + ' <b>' + val + '</b>' + ch + ' <span class="tmuted">live</span></span>')
                continue
            if not pts:
                continue
            last = pts[-1][1]
            prev = pts[-2][1] if len(pts) > 1 else None
            chg = ((last / prev - 1) * 100) if prev else None
            cc = "pos" if (chg or 0) > 0 else ("neg" if (chg or 0) < 0 else "")
            ch = (' <span class="' + cc + '">' + ('+' if (chg or 0) > 0 else '') + format(chg, '.2f') + '%</span>') if chg is not None else ''
            val = format(last, ',.2f') if last >= 1000 else format(last, '.2f')
            parts.append('<span>' + nm + ' <b>' + val + '</b>' + ch + '</span>')
        return ('<div class="tape">' + ' '.join(parts) + '</div>') if parts else ''

    macro = md.get("macro") or {}
    crp = md.get("crypto") or {}
    tape_eq = mk_tape([("SPY", bm.get("spy")), ("QQQ", bm.get("qqq")), ("SMH", bm.get("smh")), ("VIX", bm.get("vix")), ("RSP", macro.get("RSP"))])
    tape_cr = mk_tape([("BTC", bm.get("btc")), ("ETH", crp.get("eth")), ("SOL", bm.get("sol")), ("HYPE", crp.get("hype"))])
    vix_pts = bm.get("vix") or []
    vix_last = vix_pts[-1][1] if vix_pts else None
    vix_prev = vix_pts[-2][1] if len(vix_pts) > 1 else None
    eq_fg = sent.get("equity") or {}
    cr_fg = sent.get("crypto") or {}

    def regcard(kind, rgd, vs_key, vs_label, steps):
        if not rgd:
            return ""
        reg = rgd.get("current_regime", "")
        lab = rgd.get("current_label", "")
        scal = {"R1": "1.0x", "R2": "0.5x", "R3": "0.2x"}.get(reg, "-")
        vs = rgd.get(vs_key)
        vp = rgd.get("vol_pct")
        mood = []
        if vs is not None:
            mood.append(pct(vs, 1).replace('+', '') + ' vs 200d MA')
        if vp is not None:
            mood.append('vol ' + format(vp, '.0f') + 'th pct')
        if kind == "eq":
            if vix_last is not None:
                mood.append('VIX <b>' + format(vix_last, '.1f') + '</b>')
            if eq_fg.get("score") is not None:
                mood.append('F&amp;G <b>' + format(eq_fg.get("score"), '.0f') + '</b> ' + html.escape(str(eq_fg.get("rating", ""))))
        else:
            if cr_fg.get("score") is not None:
                mood.append('Crypto F&amp;G <b>' + str(cr_fg.get("score")) + '</b> ' + html.escape(str(cr_fg.get("rating", ""))))
        mood.append('exposure <b>' + scal + '</b>')
        li = ''.join('<li>' + html.escape(x) + '</li>' for x in steps)
        return ('<div class="regcard ' + kind + '"><div class="rk">' + vs_label + ' regime</div>'
                '<div class="rv">' + reg + ' &middot; ' + html.escape(lab) + '</div>'
                '<div class="rmood">' + ' &middot; '.join(mood) + '</div>'
                '<ol class="rsteps">' + li + '</ol></div>')

    regcard_eq = regcard("eq", rg0, "spy_vs_ma", "Equity", [
        "Cut gross to 0.2x: trim longs, no new directional trades.",
        "New risk only in neutral sleeves; hold cash / T-bills.",
        "Re-risk when SPY reclaims its 200d MA (back to R2)."])
    regcard_cr = regcard("cr", crg0, "btc_vs_ma", "Crypto", [
        "Kill perp carry first (funding / basis).",
        "Then close the pairs; sit in cash / stable.",
        "Re-enter only on R2: BTC back above 200d MA and funding positive."])
    news_items = (news or {}).get("items") or []

    def news_block(items, title, sub):
        nh = ""
        for it in items[:8]:
            nh += ('<div class="nitem"><span class="ntag">' + html.escape(it.get("category") or it.get("ticker", "")) + '</span>'
                   '<a href="' + html.escape(it.get("link", "")) + '" target="_blank" rel="noopener">' + html.escape(it.get("title", "")) + '</a>'
                   '<span class="nmeta">' + html.escape(it.get("source", "")) + ' &middot; ' + html.escape(it.get("published", "")) + '</span></div>')
        return ('<div class="card"><h2>' + title + '</h2><p class="desc">' + sub + '</p>'
                + (nh if nh else '<div class="empty">no news items</div>') + '</div>')

    cr_news_items = [it for it in news_items if (it.get("category") or "").lower() == "crypto"]
    eq_news_items = [it for it in news_items if (it.get("category") or "").lower() != "crypto"]
    fetched_lbl = html.escape(str((news or {}).get("fetched", "—")))
    news_eq = news_block(eq_news_items, "Equity market regime news",
                         "Equities, Fed/rates, inflation, volatility, commodities — top " + str(min(len(eq_news_items), 8)) + ", fetched " + fetched_lbl + ".")
    news_cr = news_block(cr_news_items, "Crypto market news",
                         "Crypto regime headlines — top " + str(min(len(cr_news_items), 8)) + ", fetched " + fetched_lbl + ".")

    # ---- sentiment gauges (equity vs crypto, separate) ----
    eq_fg = sent.get("equity") or {}
    cr_fg = sent.get("crypto") or {}
    vix_pts = bm.get("vix") or []
    vix_last = vix_pts[-1][1] if vix_pts else None
    vix_vals = sorted(v for _, v in vix_pts)
    vix_pctl = (sum(1 for v in vix_vals if v <= vix_last) / len(vix_vals) * 100) if (vix_vals and vix_last) else None
    vix_lo = vix_vals[0] if vix_vals else None
    vix_hi = vix_vals[-1] if vix_vals else None
    vix_read = ""
    if vix_last is not None:
        if vix_last < 15:
            vix_read = "complacent — cheap hedges, but low vol can snap back"
        elif vix_last < 20:
            vix_read = "normal — steady background risk"
        elif vix_last < 30:
            vix_read = "elevated — options are pricing real daily swings"
        else:
            vix_read = "stressed — large daily moves expected, size down"
    fg_eq_card = ('<div class="card"><h2>Sentiment — equity</h2>'
                  + DMK.gauge(eq_fg.get("score"), "CNN Fear & Greed · equity", str(eq_fg.get("rating", "")).title(), "Extreme fear", "Extreme greed")
                  + '<div class="chips">'
                  + chip("VIX", (format(vix_last, ".1f") if vix_last is not None else "—"), ("neg" if (vix_last or 0) >= 25 else ("pos" if (vix_last or 0) < 15 else "")))
                  + chip("VIX 1y percentile", (format(vix_pctl, ".0f") + "th" if vix_pctl is not None else "—"))
                  + chip("VIX 1y range", (format(vix_lo, ".0f") + " – " + format(vix_hi, ".0f") if vix_lo else "—"))
                  + '</div>'
                  + '<p class="explain"><b>What VIX means:</b> the 30-day implied volatility of the S&amp;P 500, annualised, read off SPX option prices. '
                  + 'It is what option buyers are paying for insurance — not a forecast of direction. Rough translation: VIX '
                  + (format(vix_last, ".0f") if vix_last else "—") + ' ≈ a ' + (format(vix_last / 16, ".1f") if vix_last else "—")
                  + '% expected daily move (1 sigma). Right now it reads <b>' + html.escape(vix_read) + '</b>. '
                  + 'Falling VIX = calm/risk-on; spikes = stress, usually with equity lows. It sits at the '
                  + (format(vix_pctl, ".0f") + "th percentile of the last year." if vix_pctl is not None else "—") + '</p>'
                  + '<h3>Market breadth</h3>' + DMK.breadth_html(md, bm)
                  + '<div class="note">Breadth = how many of the 11 US sector ETFs sit above their 200d MA, plus equal-weight (RSP) vs cap-weight (SPY): '
                  + 'RSP lagging means the index is carried by a few mega-caps.</div></div>')
    fg_cr_card = ('<div class="card"><h2>Sentiment — crypto</h2>'
                  + DMK.gauge(cr_fg.get("score"), "Crypto Fear & Greed", str(cr_fg.get("rating", "")).title(), "Extreme fear", "Extreme greed")
                  + '<div class="chips">'
                  + chip("BTC", (format(bm["btc"][-1][1], ",.0f") if bm.get("btc") else "—"))
                  + chip("ETH", (format(crp["eth"][-1][1], ",.0f") if crp.get("eth") else "—"))
                  + chip("SOL", (format(bm["sol"][-1][1], ",.2f") if bm.get("sol") else "—"))
                  + chip("HYPE", (format(crp["hype"][-1][1], ",.2f") if crp.get("hype") else "—"))
                  + '</div>'
                  + '<p class="explain"><b>Why it matters:</b> crypto F&amp;G is computed from volatility, momentum, volume, social and dominance — '
                  + 'extreme fear usually marks capitulation lows (contrarian), extreme greed marks crowded tops (source: alternative.me index). The two gauges are independent: '
                  + 'equity fear does not automatically mean crypto fear.</p></div>')

    funding_card = funding_carry_card()

    outlook_card = outlook_2027_equity_card()
    outlook_cards_eq = outlook_sleeve_cards("equity")
    outlook_cards_cr = outlook_sleeve_cards("crypto")
    outlook_card_cr = outlook_2027_crypto_card()

    # ---- markets tab ----
    md_sectors = DMK.sectors_html(md)
    md_themes = DMK.themes_html(md)
    md_season = DMK.seasonality_html(md)
    md_credit = DMK.credit_html(md)
    md_bonds = DMK.bonds_html(md)
    md_breadth = DMK.breadth_html(md, bm)
    aprices = load(MD_ANCHOR_PRICES) or {}

    def last_px(sym):
        r = aprices.get(sym) or {}
        rows = r.get("rows") or []
        return rows[-1][1] if rows else None

    trade_rows = ""
    if desk and desk.get("sleeves"):
        per = desk.get("per_sleeve") or 10000.0
        for sl in desk["sleeves"]:
            legs = [("LONG", k, v) for k, v in (sl.get("longs") or {}).items()] + [("SHORT", k, v) for k, v in (sl.get("shorts") or {}).items()]
            for side, sym, w in legs:
                notional = per * w
                px = last_px(sym)
                sh = (notional / px) if px else None
                trade_rows += ('<tr><td>' + html.escape(sl["label"]) + '</td><td><b>' + side + '</b></td><td>' + html.escape(sym)
                               + '</td><td class="num">' + format(w * 100, ".0f") + '%</td><td class="num">' + money0(notional)
                               + '</td><td class="num">' + (format(px, ",.2f") if px else "—") + '</td><td class="num">'
                               + (format(sh, ",.1f") if sh else "—") + '</td></tr>')
    trades_html = ('<div class="tablewrap"><table><thead><tr><th>Sleeve</th><th>Side</th><th>Ticker</th><th class="num">Weight</th>'
                   '<th class="num">$ on $10k</th><th class="num">Last px</th><th class="num">Shares</th></tr></thead><tbody>'
                   + trade_rows + '</tbody></table></div>' if trade_rows else '<div class="empty">no desk sleeves yet</div>')

    # ---- tables
    crow_html = ""
    for r in crows:
        notes = "; ".join("%s %s %s" % (html.escape(str(x.get("symbol", ""))), html.escape(str(x.get("status", ""))), money(x.get("realized_usd"))) for x in r["closed"])
        if not notes:
            notes = "—" if not r.get("open") else str(r["open"]) + " open"
        eqs = money0(r["equity"]) if r["equity"] is not None else "—"
        crow_html += '<tr><td>%s</td><td class="num %s">%s</td><td class="num %s">%s</td><td class="num">%s</td><td class="num">%s</td><td class="num">%s</td><td class="note">%s</td></tr>' % (
            r["date"], cls(r["pnl"]), money(r["pnl"]), cls(r["pnl_pct"]), pct(r["pnl_pct"]), eqs, money(r.get("realized")), money(r.get("unreal")), notes)
    zrow_html = ""
    for r in zrows:
        det = "; ".join("%s %s→%s %s %s" % (t.get("dir"), t.get("entry_time"), t.get("exit_time"), html.escape(str(t.get("reason", ""))), money(t.get("pnl_usd"))) for t in r["trades"])
        eqs = money0(r["equity"]) if r["equity"] is not None else "—"
        zrow_html += '<tr><td>%s</td><td class="num %s">%s</td><td class="num %s">%s</td><td class="num">%s</td><td class="num">%d</td><td class="note">%s</td></tr>' % (
            r["date"], cls(r["pnl"]), money(r["pnl"]), cls(r["pnl_pct"]), pct(r["pnl_pct"]), eqs, len(r["trades"]), det)
    mrow_html = ""
    for r in mrows:
        navs = money0(r["nav"]) if r.get("nav") is not None else "—"
        mrow_html += '<tr><td>%s</td><td class="note">%s</td><td class="num %s">%s</td><td class="num %s">%s</td><td class="num">%s</td><td class="num">%s</td><td class="num">%s</td></tr>' % (
            r["date"], html.escape(str(r.get("label") or "")), cls(r["pnl"]), money(r["pnl"]), cls(r["pnl_pct"]), pct(r["pnl_pct"]),
            money(r.get("fees")), money(r.get("div")), navs)

    # ---- totals
    eq_equity = sum(x for x in [zmeta.get("equity"), tmeta.get("equity")] if x is not None)
    eq_base = (zmeta.get("base") or 0) + ((tmeta.get("base") or 0) if tmeta.get("equity") is not None else 0)
    cr_equity = sum(x for x in [cmeta.get("equity"), mmeta.get("equity")] if x is not None)
    cr_base = (cmeta.get("base") or 0) + (mmeta.get("base") or 0)
    eq_ret = (eq_equity / eq_base - 1) * 100 if eq_base else None
    cr_ret = (cr_equity / cr_base - 1) * 100 if cr_base else None

    eq_sub = "0DTE " + money0(zmeta.get("equity")) + " · Theme " + (money0(tmeta.get("equity")) if tmeta.get("equity") is not None else "pending")
    cr_sub = "Crypto " + money0(cmeta.get("equity")) + " · Meteora " + money0(mmeta.get("equity"))
    tiles_eq = (group_tile("Equity books total", eq_equity, eq_base, eq_ret, eq_sub, ROYAL)
                + tile(zmeta, zst, "vs SPY " + pct(z_spy) + " · QQQ " + pct(z_qqq), ROYAL))
    tiles_cr = (group_tile("Crypto books total", cr_equity, cr_base, cr_ret, cr_sub, "#12306b")
                + tile(cmeta, cst, "vs BTC " + pct(c_btc) + " · SPY " + pct(c_spy), "#12306b")
                + tile(mmeta, mst, "vs BTC " + pct(m_btc) + " · SOL " + pct(m_sol), "#12306b"))

    css = """
:root{--ink:#0b1220;--muted:#5b6675;--line:#e3e7ee;--bg:#f3f5fa;--card:#ffffff;--pos:#15803d;--neg:#b91c1c;--royal:#4169e1;--maroon:#800020}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 Inter,system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px 64px}
header.band{background:var(--band,linear-gradient(118deg,#2f3fa8 0%,#4169e1 100%));color:#eef1fb;padding:22px 0 0;margin-bottom:18px;border-bottom:4px solid rgba(255,255,255,.35)}
body.th-eq{--accent:#4169e1;--band:linear-gradient(118deg,#2432a0 0%,#4169e1 100%)}
body.th-cr{--accent:#12306b;--band:linear-gradient(118deg,#07142e 0%,#12306b 58%,#1b4b8f 100%)}
body.th-mk{--accent:#0f766e;--band:linear-gradient(118deg,#0b2f2e 0%,#0f766e 100%)}
body.th-rp{--accent:#a63a2b;--band:linear-gradient(118deg,#3d120e 0%,#a63a2b 100%)}
body.th-op{--accent:#7c3aed;--band:linear-gradient(118deg,#2e1065 0%,#5b21b6 45%,#8b5cf6 100%)}
body.th-cn{--accent:#8b1f52;--band:linear-gradient(118deg,#000000 0%,#1a0710 38%,#5c1234 72%,#8b1f52 100%)}
body.th-fr{--accent:#14b8a6;--band:linear-gradient(118deg,#000000 0%,#06201f 40%,#0f766e 72%,#2dd4bf 100%)}
body.th-cp{--accent:#7cc4ff;--band:linear-gradient(118deg,#000000 0%,#04101d 32%,#0d3b61 68%,#7cc4ff 100%)}
.opt-card{background:#fff;border:1px solid #ddd0f5;border-radius:14px;margin-top:16px;overflow:hidden;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.opt-head{background:linear-gradient(90deg,#2e1065 0%,#6d28d9 55%,#a78bfa 100%);color:#fff;padding:14px 20px}
.opt-head h2{color:#fff;margin:0;font-size:20px;letter-spacing:-.01em}
.opt-head p{color:#ede9fe;margin:4px 0 0;font-size:12px}
.opt-card>.body{padding:14px 20px 16px;max-width:980px}
.opt-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:10px 0 4px;max-width:760px}
.opt-box{border:1px solid #e6dcfb;border-radius:10px;padding:10px 12px;background:#faf7ff}
.opt-box h4{margin:0 0 6px;font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:#5b21b6}
.opt-chip{display:inline-block;margin:2px 4px 2px 0;padding:3px 8px;border-radius:999px;background:#f1eaff;color:#4c1d95;font-size:12px;font-weight:600}
.opt-card th.c-call{color:#15803d}.opt-card th.c-put{color:#b91c1c}.opt-note{color:#5b6675;font-size:12px;margin-top:8px}
.opt-tiles{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:14px 0 6px;max-width:760px}
.opt-tile{background:#fff;border:1px solid #e6dcfb;border-radius:12px;padding:12px 14px;border-top:3px solid #7c3aed;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.opt-tile .tname{font-size:12px;color:#6b7280;margin-bottom:4px}
.opt-tile .tval{font-size:22px;font-weight:700;color:#2e1065;line-height:1.15}
.opt-tile .tmuted{font-size:11.5px;color:#6b7280;margin-top:4px}
.opt-charts{display:grid;grid-template-columns:1fr;gap:14px;margin:8px 0 4px;max-width:920px}
.opt-chart{border:1px solid #e6dcfb;border-radius:10px;padding:10px 12px;background:#fff;overflow:hidden}
.opt-chart h4{margin:0 0 2px;font-size:13px;color:#3b1d80}
.opt-chart .opt-sub{font-size:11px;color:#6b7280;margin-bottom:4px}
.opt-chart svg{width:100%;height:auto;display:block}
.opt-row td{background:#f5f0ff}
.opt-spot td{background:#ede9fe;color:#3b0a76;font-weight:700}
header.band .kicker{color:#c3d0ff}
.tabs{display:flex;gap:6px;margin-top:14px;flex-wrap:wrap}
.tab{background:rgba(255,255,255,.13);color:#e6ecff;border:1px solid rgba(255,255,255,.28);border-bottom:0;border-radius:9px 9px 0 0;padding:8px 15px;font:600 13px Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;cursor:pointer}
.tab:hover{background:rgba(255,255,255,.22)}
.tab.on{background:var(--bg);color:#0b1220;border-color:var(--bg)}
.pane{display:none}.pane.on{display:block}
.tile{border-top:3px solid var(--accent)}
header.band .wrap{padding-bottom:0}
.kicker{font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:#c9d4ff;font-weight:600}
h1{margin:6px 0 4px;font-size:26px;letter-spacing:-.01em;font-weight:700;color:#fff}
.sub{color:#dfe5ff;font-size:13px}
.metarow{display:flex;gap:18px;flex-wrap:wrap;margin-top:12px;font-size:12px;color:#d4dcff}
.metarow b{color:#fff;font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin:18px 0 6px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;box-shadow:0 1px 2px rgba(15,23,42,.04);border-top:3px solid var(--royal)}
.tile.grp{background:#fbfcff}
.tname{font-size:11px;color:var(--muted);font-weight:700;letter-spacing:.06em;text-transform:uppercase}
.tval{font-size:26px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums;margin:4px 0}
.trow{display:flex;gap:8px;align-items:baseline;font-size:13px;font-weight:600}
.tmuted{color:var(--muted);font-weight:500;font-size:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px 14px;margin-top:16px;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.card.sub{background:#fbfcff;color:#0b1220}.card.sub h2{color:#0b1220}.card.sub .brief .what,.card.sub .brief li,.card.sub ol li,.card.sub td{color:#0b1220}
.card h2{font-size:18px;margin:0;letter-spacing:-.01em}
.card h3{font-size:12px;text-transform:uppercase;letter-spacing:.09em;color:var(--muted);margin:18px 0 6px;font-weight:700}
.card p.desc{margin:4px 0 10px;color:var(--muted);font-size:13px}\n.brief{background:#f8fafc;border-left:3px solid #94a3b8;border-radius:8px;padding:9px 12px;margin:8px 0 10px;font-size:13px;line-height:1.45}\n.brief .what{color:#1f2937}
.horizon{margin-top:4px;font-size:12px;color:#1f2937}
.hzlabel{display:inline-block;background:#e2e8f0;color:#334155;font-size:10px;text-transform:uppercase;letter-spacing:.07em;font-weight:700;border-radius:5px;padding:1px 6px;margin-right:6px}\n.brief ol{margin:5px 0 0 18px;padding:0;color:var(--muted)}\n.brief li{margin:1px 0}\n.chartlabel{font-size:10.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-weight:700;margin-top:10px}
.sectitle{display:flex;align-items:center;gap:10px;margin:30px 0 0;font-size:13px;letter-spacing:.12em;text-transform:uppercase;font-weight:800;color:var(--muted)}
.sectitle:after{content:"";flex:1;height:1px;background:var(--line)}
.sectitle.eq{color:var(--royal)}.sectitle.cr{color:var(--maroon)}.sectitle.cn{color:#8b1f52}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:7px 0 6px}
.chip{background:#f8f9fc;border:1px solid var(--line);border-radius:9px;padding:6px 10px;min-width:96px}
.ck{font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-weight:700}
.cv{font-size:14px;font-weight:700;font-variant-numeric:tabular-nums}
.chart{width:100%;height:auto;display:block;margin:6px 0}
.grid{stroke:#e3e7ee;stroke-width:1}
.tick{stroke:#f1f4f9;stroke-width:1}
.zero{stroke:#9aa4b4;stroke-width:1;stroke-dasharray:3 3}
.ax{font-size:11px;fill:#5b6675}
.lbl{font-size:11px;font-weight:600}
.tablewrap{max-height:430px;overflow:auto;border:1px solid var(--line);border-radius:10px;margin-top:4px}
table{width:100%;border-collapse:collapse;font-size:13px}
thead th{position:sticky;top:0;background:#f7f9fd;text-align:left;padding:9px 12px;font-size:10.5px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);border-bottom:1px solid var(--line);z-index:1;font-weight:700}
tbody td{padding:7px 12px;border-top:1px solid #eef1f6;vertical-align:top}
tbody tr:nth-child(even) td{background:#fcfdff}
tbody tr:hover td{background:#f2f5fc}
td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td.note{color:#475569;font-size:12px}
.pos{color:var(--pos)}.neg{color:var(--neg)}.flat{color:var(--muted)}
.tape{display:flex;gap:14px;flex-wrap:wrap;align-items:baseline;font-size:12.5px;color:#334155;margin:12px 0 0}
.tape span b{font-variant-numeric:tabular-nums}
.tape .pos{color:var(--pos)}.tape .neg{color:var(--neg)}
.regbar{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;margin:16px 0 4px}
.regcard{background:var(--card);border:1.5px solid var(--line);border-radius:14px;padding:16px 18px;box-shadow:0 2px 6px rgba(15,23,42,.06)}
.regcard.eq{border-left:6px solid var(--royal);background:linear-gradient(180deg,#f7f9ff 0%,#ffffff 60%)}
.regcard.cr{border-left:6px solid var(--maroon);background:linear-gradient(180deg,#fdf6f8 0%,#ffffff 60%)}
.rk{font-size:10.5px;text-transform:uppercase;letter-spacing:.12em;color:var(--muted);font-weight:800}
.rv{display:inline-block;margin:4px 0 6px;font-size:20px;font-weight:800;letter-spacing:-.01em}
.regcard.eq .rv{color:var(--royal)}.regcard.cr .rv{color:var(--maroon)}
.rmood{font-size:12.5px;color:#334155;margin:2px 0 8px}
.rmood b{font-variant-numeric:tabular-nums}
.rsteps{margin:0 0 2px 18px;padding:0;font-size:13px;color:#1f2937}
.rsteps li{margin:3px 0}
.nitem{display:flex;gap:8px;align-items:baseline;padding:7px 0;border-top:1px solid #eef1f6;font-size:13px}
.nitem:first-of-type{border-top:0}
.ntag{flex:0 0 auto;font-size:10px;text-transform:uppercase;letter-spacing:.06em;font-weight:800;color:#334155;background:#eef1f6;border-radius:5px;padding:1px 6px}
.nitem a{color:#1f2937;text-decoration:none}
.nitem a:hover{text-decoration:underline}
.nmeta{flex:0 0 auto;margin-left:auto;color:var(--muted);font-size:11px;white-space:nowrap}
.foot{margin-top:22px;color:var(--muted);font-size:12px;line-height:1.6}
.foot b{color:#334155}
.empty{color:var(--muted);font-size:13px;padding:8px 0}
.tile{border-top:3px solid var(--accent)}
.gauge{background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:10px 0 6px}
.gauge+.gauge{margin-top:8px}
.gtitle{display:flex;justify-content:space-between;align-items:baseline;font-size:10.5px;text-transform:uppercase;letter-spacing:.09em;font-weight:800;color:var(--muted)}
.gnum{font-size:22px;font-weight:800;color:var(--ink);letter-spacing:-.02em}
.gsub{font-size:11px;color:var(--muted);font-weight:600;margin-left:2px}
.gtrack{position:relative;height:10px;border-radius:5px;margin:10px 2px 5px;background:linear-gradient(90deg,#b91c1c 0%,#f59e0b 42%,#a3d63a 66%,#15803d 100%)}
.gmark{position:absolute;top:-4px;width:4px;height:18px;background:#0b1220;border-radius:2px;transform:translateX(-2px)}
.glabels{display:flex;justify-content:space-between;font-size:10.5px;color:var(--muted)}
.season{margin-top:4px}
.srow{display:grid;grid-template-columns:58px 1fr 78px 74px 52px;gap:8px;align-items:center;padding:2px 0;font-size:12.5px}
.smon{font-weight:700;color:#334155}
.sbar{position:relative;height:9px;background:#f1f4f9;border-radius:5px}
.sbarin{position:absolute;top:0;height:9px;border-radius:5px;background:var(--pos)}
.sbarin.neg{background:var(--neg)}
.snum{text-align:right;font-variant-numeric:tabular-nums}
.snum.nm{color:var(--muted)}
.pane .metarow{color:#475569}
.pane .metarow b{color:#0b1220}
.regbar.single{grid-template-columns:1fr}
.explain{font-size:13px;color:#334155;line-height:1.55;margin:8px 0 2px}
.explain b{color:#0b1220}

code{background:#f1f4f9;border:1px solid var(--line);border-radius:5px;padding:0 4px;font-size:11.5px}
"""

    body = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Strategy Dashboard - Equity</title><style>__CSS__</style></head><body class="th-eq">
<header class="band"><div class="wrap">
<div class="kicker">Paper books · simulated · For Hz's reference</div>
<h1 id="dash-title">Strategy Dashboard - Equity</h1>
<nav class="tabs" role="tablist">
<button class="tab on" data-tab="eq" data-title="Strategy Dashboard - Equity">Equity</button>
<button class="tab" data-tab="cr" data-title="Strategy Dashboard - Crypto">Crypto</button>
<button class="tab" data-tab="cp" data-title="Strategy Dashboard - Current Portfolio">Current Portfolio</button>
<button class="tab" data-tab="mk" data-title="Strategy Dashboard - Markets &amp; Macro">Markets &amp; Macro</button>
<button class="tab" data-tab="cn" data-title="Strategy Dashboard - Concentration">Concentration</button>
<button class="tab" data-tab="op" data-title="Strategy Dashboard - Options">Options</button>
<button class="tab" data-tab="rp" data-title="Strategy Dashboard - Research Papers">Research Papers</button>
<button class="tab" data-tab="fr" data-title="Strategy Dashboard - Data Freshness">Data Freshness</button>
</nav>
</div></header>
<div class="wrap">
<section class="pane on" id="pane-eq">
__TAPE_EQ__
<div class="regbar single">__REGCARD_EQ__</div>
<div class="metarow"><span>Generated <b>__NOW__</b></span><span>0DTE marks to <b>__ZLAST__</b></span><span>Theme marks to <b>__TLAST__</b></span></div>
__FG_EQ__
<div class="tiles">__TILES_EQ__</div>
__NEWS_EQ__

<div class="card">
<h2>Equity books — combined vs benchmarks</h2>
__BRIEF_EQ__
<p class="desc">SPY 0DTE premium paper + theme paper (once it has marks), indexed to 0% at the first common equity mark (__EQSTART__). Dashed = SPY and QQQ.</p>
__EQCHART__
<div class="chips">__EQSTATS__</div>
</div>

<div class="card">
<h2>SPY 0DTE — premium paper book</h2>
__BRIEF_Z__
<p class="desc">__ZDESC__</p>
__ZCHART__
<h3>Daily P&amp;L (trade days)</h3>
__ZBARS__
<div class="chips">__ZSTATS__</div>
<h3>Daily breakdown</h3>
<div class="tablewrap"><table><thead><tr><th>Date</th><th class="num">Day PnL</th><th class="num">Day %</th><th class="num">Equity</th><th class="num">Trades</th><th>Details</th></tr></thead>
<tbody>__ZROWS__</tbody></table></div>
</div>

<div class="card">
<h2>Theme paper — AI/semi long-short</h2>
__BRIEF_T__
__TBODY__
</div>

__ANCHORS__
__DESK__
__OUTLOOK_2027__
__OUTLOOK_CARDS_EQ__
__NEUTRAL_EQ__
</section>

<section class="pane" id="pane-cr">
__TAPE_CR__
<div class="regbar single">__REGCARD_CR__</div>
<div class="metarow"><span>Generated <b>__NOW__</b></span><span>Crypto marks to <b>__CLAST__</b></span><span>Meteora marks to <b>__MLAST__</b></span></div>
__FG_CR__
<div class="tiles">__TILES_CR__</div>
__NEWS_CR__
__CRYPTO_REPORT__

<div class="card">
<h2>Crypto books — combined vs benchmarks</h2>
__BRIEF_CR__
<p class="desc">CryptoTrade paper book + Meteora DLMM LP, indexed to 0% at the first common mark (__CRSTART__). Dashed = BTC and SOL.</p>
__CRCHART__
<div class="chips">__CRSTATS__</div>
</div>

<div class="card">
<h2>Crypto — CryptoTrade paper book</h2>
__BRIEF_C__
<p class="desc">__CDESC__</p>
__CHART__
<h3>Daily P&amp;L</h3>
__CBARS__
<div class="chips">__CSTATS__</div>
<h3>Daily breakdown</h3>
<div class="tablewrap"><table><thead><tr><th>Date</th><th class="num">Day PnL</th><th class="num">Day %</th><th class="num">Equity</th><th class="num">Cum. realized</th><th class="num">Unrealized</th><th>Closed / notes</th></tr></thead>
<tbody>__CROWS__</tbody></table></div>
</div>

<div class="card">
<h2>Meteora DLMM LP — weekly paper marks</h2>
__BRIEF_M__
<p class="desc">__MDESC__</p>
__MCHART__
<h3>Weekly net P&amp;L</h3>
__MBARS__
<div class="chips">__MSTATS__</div>
<h3>Weekly breakdown</h3>
<div class="tablewrap"><table><thead><tr><th>Week date</th><th>Label</th><th class="num">Net PnL</th><th class="num">Week %</th><th class="num">Fees</th><th class="num">Divergence</th><th class="num">NAV close</th></tr></thead>
<tbody>__MROWS__</tbody></table></div>
</div>

__NEUTRAL_CR__
__FUNDING_CARRY__
__OUTLOOK_2027_CR__
__OUTLOOK_CARDS_CR__
</section>
<section class="pane" id="pane-cp">__CURRENT_PORTFOLIO__</section>

<section class="pane" id="pane-mk">
__MD_LEVERAGE__
<div class="card">
<h2>What this tab is</h2>
<p class="desc">Market context for the paper books: breadth and sentiment, US sectors and themes, seasonality, credit and bonds, and the desk baskets sized as possible trades. Data is daily closes (Yahoo), Treasury yield curve (US Treasury), crypto prices (CoinGecko). Not investment advice.</p>
</div>
<div class="card">
<h2>Market breadth</h2>
<p class="desc">How broad the move is. Sector breadth counts the 11 US sector ETFs above their 200d MA; RSP vs SPY compares equal-weight with cap-weight (a lagging RSP means mega-caps are carrying the index).</p>
__MD_BREADTH__
</div>
<div class="card">
<h2>Sectors — 11 US sector ETFs</h2>
<p class="desc">Total return by lookback window, price only, from daily closes.</p>
__MD_SECTORS__
</div>
<div class="card">
<h2>Themes — thematic ETFs</h2>
<p class="desc">Semis, software, robotics/AI, biotech, solar, defence, banks, gold, oil, bitcoin.</p>
__MD_THEMES__
</div>
<div class="card">
<h2>Seasonality — SPY by calendar month</h2>
__MD_SEASON__
</div>
<div class="card">
<h2>Credit &amp; bonds</h2>
<p class="desc">Rates from the US Treasury par yield curve (latest published); bond ETFs by lookback. Credit risk appetite = high-yield total return minus Treasury return: positive means credit is outperforming (risk-on), negative means credit is lagging (stress).</p>
__MD_CREDIT__
<h3>Bond ETFs</h3>
__MD_BONDS__
</div>
<div class="card">
<h2>Possible trades — today's desk baskets</h2>
<p class="desc">The three desk sleeves sized at the full plan for a $10k sleeve (shares = notional / last close). The regime card on the Equity tab scales real risk: in R3 only 0.2x of this is allowed, so treat the full size as the plan, not the order. Gross of costs and borrow; shorts need borrow.</p>
__MD_TRADES__
</div>
<div class="card">
<h2>Method &amp; notes</h2>
<div class="foot">
<b>Groups:</b> equity books and crypto books are reported separately — no combined cross-asset total.<br>
<b>Chart colours:</b> dim line = backtest, <b style="color:#b45309">amber line + dashed vertical = forward paper</b> (simulated per-strategy allocation from the paper anchor — 2026-12-21 for the neutral sleeves, 2027 sleeves and anchors, each marked on daily closes; books that were already running before the anchor — 0DTE, CryptoTrade, Meteora — show their full paper curve as-is).<br>
<b>Crypto:</b> day PnL = change in marked equity (includes unrealized); realized is cumulative over closed trades. Benchmark: BTC and SOL from the first mark date.<br>
<b>0DTE:</b> contract marks are Black-Scholes on the replayed session (VIX close as vol), not a real fill. Equity is a step series — flat on days with no trade. Benchmark: SPY and QQQ from the first trade date.<br>
<b>Meteora:</b> weekly marks (Sunday), net = fees − divergence (IL) net of costs; NAV stepped daily for charting only. Benchmark: BTC and SOL from the first week.<br>
<b>Theme paper:</b> long AI/semi sleeve hedged with a 40% QQQ short notional, 100k base, daily marks from Yahoo closes, benchmark SMH.<br>
<b>Desk anchors:</b> illustrative backtest with stated baskets (see <code>memory/desk_anchors/config.json</code>), daily rebalanced, gross of costs and borrow; forward paper book from 2026-12-23 (10k each, daily marks).<br>
<b>Regime headlines:</b> equity = SPY vs 200d MA + 20d vol percentile; crypto = BTC vs 200d MA + vol percentile; exposure scalar 1.0/0.5/0.2 (R1/R2/R3).<br>
<b>Sentiment:</b> CNN Fear &amp; Greed (equities) and alternative.me (crypto), cached daily; VIX from Yahoo (^VIX) close.<br>
<b>News:</b> Google News RSS by category (equities, Fed/rates, inflation, volatility, commodities, crypto), 3-day window, deduped; refreshed each build.<br>
<b>Markets tab:</b> sectors/themes/breadth from Yahoo daily closes (sectors = XLK XLF XLV XLY XLP XLE XLI XLB XLRE XLU XLC), seasonality from SPY monthly closes (price only), Treasury curve from home.treasury.gov, crypto prices from CoinGecko — cached in memory/market/markets_data.json (last fetch: __MDFETCH__).<br>
<b>Benchmarks:</b> SPY, QQQ via Yahoo Finance daily closes; BTC, SOL via CoinGecko daily — cached in workspace memory/market/paper_benchmarks.json, refreshed each build (last fetch: __BFETCH__).<br>
<b>News disclaimer:</b> a general guideline for anyone reading, not advice.
</div>
</div>
</section>

<section class="pane" id="pane-cn">__NEUTRAL_AUDIT__</section>
<section class="pane" id="pane-rp">__PAPERS_PANE__</section>
<section class="pane" id="pane-op">__SPY_OPTIONS__</section>
<section class="pane" id="pane-fr">__FRESH__</section>
</div>
<script>
(function(){
  var tabs=document.querySelectorAll('.tab');
  function go(id){
    var found=false;
    tabs.forEach(function(t){var on=t.dataset.tab===id;t.classList.toggle('on',on);if(on)found=t;});
    if(!found){id='eq';tabs[0].classList.add('on');found=tabs[0];}
    document.querySelectorAll('.pane').forEach(function(p){p.classList.toggle('on',p.id==='pane-'+id);});
    var t=document.getElementById('dash-title');
    t.innerHTML=found.dataset.title;
    document.title=found.dataset.title.replace(/&amp;/g,'&');
    document.body.className='th-'+id;
    if(location.hash!=='#'+id){history.replaceState(null,'','#'+id);}
  }
  tabs.forEach(function(t){t.addEventListener('click',function(){go(t.dataset.tab);});});
  var h=(location.hash||'#eq').slice(1);
  if(['eq','cr','cp','mk','cn','op','rp','fr'].indexOf(h)<0){h='eq';}
  go(h);
})();
</script>
</body></html>"""

    reps = {
        "__CSS__": css, "__NOW__": NOW, "__FRESH__": freshness_card(),
        "__CLAST__": cmeta.get("last") or "—", "__ZLAST__": zmeta.get("last") or "—", "__MLAST__": mmeta.get("last") or "—",
        "__TLAST__": (tmeta.get("last") or "—"),
        "__TILES_EQ__": tiles_eq, "__TILES_CR__": tiles_cr,
        "__TAPE_EQ__": tape_eq, "__TAPE_CR__": tape_cr,
        "__REGCARD_EQ__": regcard_eq, "__REGCARD_CR__": regcard_cr,
        "__FG_EQ__": fg_eq_card, "__FG_CR__": fg_cr_card,
        "__NEWS_EQ__": news_eq, "__NEWS_CR__": news_cr,
        "__NEUTRAL_EQ__": neu_eq_html, "__CURRENT_PORTFOLIO__": _cp_html, "__NEUTRAL_AUDIT__": neu_audit_pane, "__NEUTRAL_CR__": neu_cr_html, "__FUNDING_CARRY__": funding_card, "__OUTLOOK_2027__": outlook_card, "__OUTLOOK_2027_CR__": outlook_card_cr, "__OUTLOOK_CARDS_EQ__": outlook_cards_eq, "__OUTLOOK_CARDS_CR__": outlook_cards_cr, "__CRYPTO_REPORT__": crypto_report_card(),
        "__SPY_OPTIONS__": spy_options_pane(),
        "__MD_LEVERAGE__": leverage_stress_card(), "__MD_BREADTH__": md_breadth, "__MD_SECTORS__": md_sectors, "__MD_THEMES__": md_themes,
        "__MD_SEASON__": md_season, "__MD_CREDIT__": md_credit, "__MD_BONDS__": md_bonds, "__MD_TRADES__": trades_html,
        "__MDFETCH__": html.escape(str((md or {}).get("fetched", "unavailable"))),
        "__EQSTART__": eq_dates[0] if eq_group else "—",
        "__EQCHART__": eq_chart,
        "__EQSTATS__": stat_chips(eq_st, "SPY " + pct(bench_ret("spy", eq_dates[0], eq_dates[-1])) + " · QQQ " + pct(bench_ret("qqq", eq_dates[0], eq_dates[-1]))) if eq_group else "",
        "__CRSTART__": cr_dates[0] if cr_group else "—",
        "__CRCHART__": cr_chart,
        "__CRSTATS__": stat_chips(cr_st, "BTC " + pct(bench_ret("btc", cr_dates[0], cr_dates[-1])) + " · SOL " + pct(bench_ret("sol", cr_dates[0], cr_dates[-1]))) if cr_group else "",
        "__CDESC__": "Daily marks from " + c_start + " · benchmark BTC and SPY over the same window.",
        "__CHART__": c_chart, "__CBARS__": c_bars,
        "__CSTATS__": stat_chips(cst, "BTC " + pct(c_btc) + " · SPY " + pct(c_spy)),
        "__CROWS__": crow_html,
        "__ZDESC__": "Trade days " + z_start + " to " + (z_eq[-1][0] if z_eq else "—") + " · benchmark SPY and QQQ.",
        "__ZCHART__": z_chart, "__ZBARS__": z_bars,
        "__ZSTATS__": stat_chips(zst, "SPY " + pct(z_spy) + " · QQQ " + pct(z_qqq)),
        "__ZROWS__": zrow_html,
        "__TBODY__": t_body,
        "__ANCHORS__": anc_html,
        "__DESK__": desk_html,
        "__PAPERS_PANE__": papers_pane(),
        "__MDESC__": "Weekly marks from " + m_start + " to " + (m_eq[-1][0] if m_eq else "—") + " · benchmark BTC and SOL.",
        "__MCHART__": m_chart, "__MBARS__": m_bars,
        "__MSTATS__": stat_chips(mst, "BTC " + pct(m_btc) + " · SOL " + pct(m_sol)),
        "__MROWS__": mrow_html,
        "__BFETCH__": str(bm.get("fetched", "unavailable")),
        "__BRIEF_EQ__": brief("All paper equity sleeves in one curve: SPY 0DTE premium + AI/semi theme long-short.",
            ["Daily marks per sleeve, summed; rebased at the first common mark.",
             "Benchmarks: SPY and QQQ over the same window."],
            "Medium-term blend — 0DTE intraday + theme weeks to months"),
        "__BRIEF_Z__": brief("Same-day SPY option premium selling on an opening-range break; gamma regime picks the play.",
            ["Positive gamma (RANGE): fade the gamma pocket — scale half at the pocket strike, trail the rest, exit on a 5-min close outside the pin band.",
             "Negative gamma (CONTINUATION): trade the gamma flip — enter on a 5-min close beyond it that holds the retest, let it run past the expected move, exit on a 5-min close back inside flip ±1.",
             "Take-profit ladder: 60% just inside the reachable wall, last 40% at the wall; no wall → all out at 0.8× expected move.",
             "Flat by the close; P&L is a Black-Scholes mark on the replay (not a real fill)."],
            "Intraday / same-day (0DTE) — flat by the close"),
        "__BRIEF_T__": brief("Long AVGO, NVDA, TSM, META, MSI (the strong AI/semi leaders), hedged with a 40% QQQ short notional.",
            ["Fixed weights, reviewed monthly; marked daily on Yahoo closes.",
             "The unscaled version of this theme is the A1 desk sleeve, which shorts the weaker neoclouds (CRWV, BRUN, NBIS, APLD) instead of QQQ.",
             "Benchmark SMH; hedge leg marked daily."],
            "Swing / medium-term — weeks to months"),
        "__BRIEF_CR__": brief("Crypto spot book (CryptoTrade) + Meteora DLMM LP in one curve.",
            ["Spot marked daily, LP weekly; summed and rebased at the first common mark.",
             "Benchmarks: BTC and SOL."],
            "Medium-term — spot days to weeks, LP weeks"),
        "__BRIEF_C__": brief("Spot crypto paper book.",
            ["Entry/exit on signals, marked daily; realised and unrealised tracked separately."],
            "Short-term — days to weeks"),
        "__BRIEF_M__": brief("Solana DLMM LP positions; P&L = fees earned minus divergence (IL) and costs.",
            ["Weekly Sunday mark at bin prices; net = fees - divergence - costs."],
            "Short-term / active LP — days to weeks between re-centres"),
    }
    for k, v in reps.items():
        body = body.replace(k, v)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(body)
    (WS / "paper-pnl.html").write_text(body)
    snap = OUT.with_suffix(".json")
    snap.write_text(json.dumps(dict(generated=NOW,
        equity_total=eq_equity, equity_base=eq_base, crypto_total=cr_equity, crypto_base=cr_base,
        crypto=[dict(date=r["date"], pnl=r["pnl"], pnl_pct=r["pnl_pct"], equity=r["equity"]) for r in crows],
        zero_dte=[dict(date=r["date"], pnl=r["pnl"], pnl_pct=r["pnl_pct"], equity=r["equity"], trades=len(r["trades"])) for r in zrows],
        meteora=mrows, theme=trows), indent=1))
    print("wrote", OUT, len(body), "bytes; crypto days", len(crows), "0dte days", len(zrows), "meteora weeks", len(mrows), "theme rows", len(trows), "anchors", len(anc.get("anchors", [])) if anc else 0)

main()
