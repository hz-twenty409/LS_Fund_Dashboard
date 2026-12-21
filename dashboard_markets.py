#!/usr/bin/env python3
"""Markets & macro tab rendering for the strategy dashboard (sectors, themes, seasonality,
breadth, credit & bonds, sentiment gauges). Pure functions: takes the markets_data dict."""
import html, datetime, statistics as st

SECTOR_NAMES = {"XLK": "Technology", "XLF": "Financials", "XLV": "Health care", "XLY": "Cons. discretionary",
                "XLP": "Cons. staples", "XLE": "Energy", "XLI": "Industrials", "XLB": "Materials",
                "XLRE": "Real estate", "XLU": "Utilities", "XLC": "Comm. services"}
THEME_NAMES = {"SMH": "Semiconductors", "SOXX": "Semis (alt)", "IGV": "Software", "BOTZ": "Robotics / AI",
               "ARKK": "ARK Innovation", "XBI": "Biotech", "TAN": "Solar", "ITA": "Aerospace / defence",
               "KRE": "Regional banks", "IBIT": "Bitcoin ETF", "GLD": "Gold", "USO": "WTI oil"}
BOND_NAMES = {"TLT": "20y+ Treasuries", "IEF": "7-10y Treasuries", "SHY": "1-3y Treasuries",
              "HYG": "US high yield credit", "LQD": "US investment grade", "EMB": "EM USD debt"}
MACRO_NAMES = {"DX-Y.NYB": "Dollar index (DXY)", "GC=F": "Gold futures", "CL=F": "WTI crude",
               "^TNX": "US 10y yield", "^IRX": "US 3m yield", "^VIX": "VIX", "RSP": "S&P 500 equal weight", "SPY": "S&P 500"}


def _last(series):
    return series[-1][1] if series else None


def _at(series, days_back):
    """value at the last point, plus the closest point at least days_back calendar days earlier"""
    if not series:
        return None, None
    last_d = datetime.date.fromisoformat(series[-1][0])
    target = last_d - datetime.timedelta(days=days_back)
    val = None
    for d, v in series:
        if datetime.date.fromisoformat(d) <= target:
            val = v
        else:
            break
    return series[-1][1], val


def ret(series, days_back):
    last, prev = _at(series, days_back)
    if last is None or not prev:
        return None
    return (last / prev - 1) * 100


def ma(series, n=200):
    vals = [v for _, v in series][-n:]
    return sum(vals) / len(vals) if len(vals) >= min(60, n) else None


def _cls(x):
    return "pos" if (x or 0) > 0 else ("neg" if (x or 0) < 0 else "")


def _pct(x, d=1):
    return "—" if x is None else (("+" if x > 0 else "") + format(x, ".%df" % d) + "%")


def gauge(score, title, top_label="", left="Extreme fear", right="Extreme greed"):
    """0-100 sentiment bar with a marker (Leki-style mood gauge)."""
    if score is None:
        return '<div class="card"><h2>' + html.escape(title) + '</h2><div class="empty">unavailable</div></div>'
    s = max(0.0, min(100.0, float(score)))
    return ('<div class="gauge"><div class="gtitle">' + html.escape(title) + '<span class="gnum">' + format(s, ".0f")
            + '<span class="gsub">/100</span></span></div>'
            '<div class="gtrack"><div class="gmark" style="left:' + format(s, ".1f") + '%"></div></div>'
            '<div class="glabels"><span>' + html.escape(left) + '</span><span>' + html.escape(top_label) + '</span><span>'
            + html.escape(right) + '</span></div></div>')


def _row(name, note, series, cols):
    tds = ""
    for days in cols:
        v = ret(series, days)
        tds += '<td class="num ' + _cls(v) + '">' + _pct(v) + '</td>'
    m = ma(series)
    last = _last(series)
    p200 = ((last / m - 1) * 100) if (m and last) else None
    return ('<tr><td>' + html.escape(name) + '</td><td class="note">' + html.escape(note) + '</td>' + tds
            + '<td class="num ' + _cls(p200) + '">' + _pct(p200) + '</td></tr>')


def _table(items, data, cols, days_lbl):
    head = '<tr><th>Instrument</th><th>Theme</th>' + ''.join('<th class="num">' + d + '</th>' for d in days_lbl) + '<th class="num">vs 200d MA</th></tr>'
    rows = ""
    for sym, note in items:
        s = (data or {}).get(sym)
        if s:
            rows += _row(sym, note, s, cols)
    return ('<div class="tablewrap"><table><thead>' + head + '</thead><tbody>' + rows + '</tbody></table></div>'
            if rows else '<div class="empty">market data not available yet</div>')


def sectors_html(md):
    return _table(list(SECTOR_NAMES.items()), md.get("sectors"), (7, 30, 91, 182), ("1w", "1m", "3m", "6m"))


def themes_html(md):
    return _table(list(THEME_NAMES.items()), md.get("themes"), (7, 30, 91, 182), ("1w", "1m", "3m", "6m"))


def bonds_html(md):
    return _table([(k, BOND_NAMES.get(k, k)) for k, _ in BOND_NAMES.items()], md.get("bonds"), (7, 30, 91, 182),
                  ("1w", "1m", "3m", "6m"))


def breadth_html(md, bm):
    secs = md.get("sectors") or {}
    above = 0
    total = 0
    below = []
    for sym in SECTOR_NAMES:
        s = secs.get(sym)
        if not s:
            continue
        m = ma(s)
        last = _last(s)
        if m and last:
            total += 1
            if last > m:
                above += 1
            else:
                below.append(sym)
    parts = []
    if total:
        pct_above = above / total * 100
        tone = "pos" if pct_above >= 60 else ("neg" if pct_above <= 35 else "")
        parts.append('<div class="chip"><div class="ck">Sectors above 200d MA</div><div class="cv ' + tone + '">'
                     + str(above) + ' / ' + str(total) + '</div></div>')
        if below:
            parts.append('<div class="chip"><div class="ck">Below 200d MA</div><div class="cv">' + html.escape(", ".join(below)) + '</div></div>')
    rsp = (md.get("macro") or {}).get("RSP")
    spy = (md.get("macro") or {}).get("SPY")
    if rsp and spy:
        for days, lbl in ((30, "RSP vs SPY 1m"), (91, "RSP vs SPY 3m")):
            a, b = ret(rsp, days), ret(spy, days)
            if a is not None and b is not None:
                d = a - b
                parts.append('<div class="chip"><div class="ck">' + lbl + '</div><div class="cv ' + _cls(d) + '">' + _pct(d) + '</div></div>')
    return ('<div class="chips">' + ''.join(parts) + '</div>' if parts else '<div class="empty">breadth data not available yet</div>')


def seasonality_html(md, today=None):
    """SPY monthly returns by calendar month from monthly closes."""
    rows = md.get("spy_monthly") or []
    if len(rows) < 36:
        return '<div class="empty">seasonality needs monthly SPY history</div>'
    by_month = {m: [] for m in range(1, 13)}
    prev = None
    for d, c in rows:
        y, m = int(d[:4]), int(d[5:7])
        if prev:
            by_month[m].append(c / prev - 1)
        prev = c
    cur = int((today or datetime.date.today().isoformat())[5:7])
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    bars = ""
    mx = 0.01
    for m in range(1, 13):
        if by_month[m]:
            mx = max(mx, abs(st.mean(by_month[m])))
    for m in range(1, 13):
        v = by_month[m]
        if not v:
            continue
        avg = st.mean(v) * 100
        win = sum(1 for x in v if x > 0) / len(v) * 100
        w = abs(avg) / (mx * 100) * 50
        left = 50 if avg >= 0 else 50 - w
        col = "pos" if avg >= 0 else "neg"
        hl = ' style="font-weight:800"' if m == cur else ''
        bars += ('<div class="srow"' + hl + '><div class="smon">' + names[m - 1] + (' ◀' if m == cur else '') + '</div>'
                 '<div class="sbar"><div class="sbarin ' + col + '" style="left:' + format(left, ".1f") + '%;width:' + format(w, ".1f") + '%"></div></div>'
                 '<div class="snum ' + col + '">' + ('+' if avg > 0 else '') + format(avg, ".2f") + '%</div>'
                 '<div class="snum">' + format(win, ".0f") + '% win</div><div class="snum nm">' + str(len(v)) + ' yrs</div></div>')
    rows_html = ('<div class="season">' + bars + '</div>'
                 '<div class="note">Average monthly SPY return by calendar month over ' + str(len(rows) // 12)
                 + ' years (price only, not total return). Win = share of years with a positive month. Sample sizes 3-4 per month are thin — treat as a tilt, not a signal.</div>')
    return rows_html


def credit_html(md):
    """Treasury curve + credit risk appetite from the treasury CSV stored by markets_data."""
    t = md.get("treasury") or {}
    curve = t.get("curve") or {}
    parts = []
    if curve:
        order = [("3 Mo", "3m"), ("2 Yr", "2y"), ("5 Yr", "5y"), ("10 Yr", "10y"), ("30 Yr", "30y")]
        for k, lbl in order:
            if k in curve:
                parts.append('<div class="chip"><div class="ck">' + lbl + ' yield</div><div class="cv">' + format(curve[k], ".2f") + '%</div></div>')
        if "10 Yr" in curve and "2 Yr" in curve:
            sp = curve["10 Yr"] - curve["2 Yr"]
            parts.append('<div class="chip"><div class="ck">10y−2y slope</div><div class="cv ' + ('neg' if sp < 0 else '') + '">'
                         + format(sp * 100, ".0f") + ' bp</div></div>')
        if "10 Yr" in curve and "3 Mo" in curve:
            sp = curve["10 Yr"] - curve["3 Mo"]
            parts.append('<div class="chip"><div class="ck">10y−3m slope</div><div class="cv ' + ('neg' if sp < 0 else '') + '">'
                         + format(sp * 100, ".0f") + ' bp</div></div>')
    b = md.get("bonds") or {}
    for sym, lbl in (("HYG", "HY credit 1m"), ("LQD", "IG credit 1m"), ("TLT", "20y Tsy 1m")):
        v = ret(b.get(sym) or [], 30)
        if v is not None:
            parts.append('<div class="chip"><div class="ck">' + lbl + '</div><div class="cv ' + _cls(v) + '">' + _pct(v) + '</div></div>')
    hyg, ief = b.get("HYG") or [], b.get("IEF") or []
    if hyg and ief:
        for days, lbl in ((30, "HY minus Tsy 1m (appetite)"),):
            a, c = ret(hyg, days), ret(ief, days)
            if a is not None and c is not None:
                d = a - c
                parts.append('<div class="chip"><div class="ck">' + lbl + '</div><div class="cv ' + _cls(d) + '">' + _pct(d) + '</div></div>')
    return ('<div class="chips">' + ''.join(parts) + '</div>' if parts else '<div class="empty">bond/credit data not available yet</div>')
