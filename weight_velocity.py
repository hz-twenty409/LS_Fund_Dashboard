#!/usr/bin/env python3
"""weight_velocity.py — Weight-Velocity Tracker (Hz 2026-12-26, prompt v2).

Measures where index weight is moving for a concentrated long portfolio:
  * current SPY and QQQ constituent weights (issuer / provider files)
  * a price-driven weight history across five quarter-ends (proxy: current
    shares held x price; index additions / share issuance are NOT in the proxy
    and are reported separately)
  * the v2 screen: relative weight up >= 25% over four quarters AND rising in
    at least 3 of the 4 quarters; ranked by relative change
  * business confirmation from SEC XBRL (TTM revenue growth, operating margin);
    analyst revisions are not available free -> reported as missing
  * core monitor (NVDA AVGO META TSM + LLY candidate) and a swap read

Zero-LLM, mechanical. Writes memory/weight_velocity/state.json for the
dashboard card. Missing data is reported as missing, never estimated.
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys
import time
import urllib.request

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
DIR = WS / "memory/weight_velocity"
DIR.mkdir(parents=True, exist_ok=True)
STATE = DIR / "state.json"
PXFILE = DIR / "prices.json"
SPYX = DIR / "spy_holdings.xlsx"
QQQJ = DIR / "qqq_holdings.json"
FUND = DIR / "fundamentals.json"
SEC_JSON = DIR / "sec_tickers.json"
SECT_JSON = DIR / "sectors.json"


def industries(tickers):
    """SEC SIC description per ticker (what the business actually does), cached in sectors.json."""
    try:
        cache = json.loads(SECT_JSON.read_text())
    except Exception:
        cache = {}
    dirty = False
    smap = None
    for t in tickers:
        if t in cache and cache[t]:
            continue
        if smap is None:
            try:
                smap = json.loads(SEC_JSON.read_text())
            except Exception:
                smap = {}
        cik = None
        for v in (smap or {}).values():
            if isinstance(v, dict) and str(v.get("ticker", "")).upper() == t:
                cik = str(v.get("cik_str", "")).zfill(10)
                break
        if not cik:
            cache[t] = ""
            continue
        try:
            d = json.loads(fetch("https://data.sec.gov/submissions/CIK%s.json" % cik, ua=UA_SEC))
            cache[t] = (d.get("sicDescription") or "").strip()
        except Exception:
            cache[t] = ""
        dirty = True
        time.sleep(0.12)
    if dirty:
        try:
            SECT_JSON.write_text(json.dumps(cache, indent=0))
        except Exception:
            pass
    return cache

UA_BROWSER = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
UA_SEC = "OrphanCrawl research research@orphancrawl.local"

SPY_URL = "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx"
QQQ_URL = "https://stockanalysis.com/etf/qqq/holdings/"
SA_HIST = "https://stockanalysis.com/api/symbol/s/%s/history?range=5Y"

CORE = ["NVDA", "AVGO", "META", "TSM"]
CANDIDATE = "LLY"
SPY_TOP_N = 150


def fetch(url, ua=UA_BROWSER, timeout=25, binary=False, retries=2):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": ua, "Accept": "*/*",
                "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
            return b if binary else b.decode("utf-8", "replace")
        except Exception as e:  # noqa
            last = e
            time.sleep(1.5)
    raise RuntimeError("fetch failed %s: %s" % (url, last))


# ---------- holdings ----------
def spy_holdings():
    b = fetch(SPY_URL, binary=True, timeout=40)
    if len(b) < 20000 or not b[:2] == b"PK":
        raise RuntimeError("spy xlsx looks wrong (%d bytes)" % len(b))
    SPYX.write_bytes(b)
    import openpyxl
    wb = openpyxl.load_workbook(SPYX, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(min_row=1, values_only=True))
    as_of = ""
    hdr_i = None
    for i, r in enumerate(rows[:12]):
        if r and str(r[0]).strip().lower() == "holdings:" and len(r) > 1:
            as_of = str(r[1]).replace("As of", "").strip()
        if r and str(r[0]).strip().lower() == "name" and "ticker" in \
                [str(x).strip().lower() if x else "" for x in r[:4]]:
            hdr_i = i
    if hdr_i is None:
        raise RuntimeError("spy holdings header not found")
    hdr = [str(x).strip() if x else "" for x in rows[hdr_i]]
    ci = {k.lower(): n for n, k in enumerate(hdr)}
    out = []
    for r in rows[hdr_i + 1:]:
        t = r[ci["ticker"]]
        if not t or not str(t).strip():
            continue
        t = str(t).strip().upper()
        try:
            w = float(r[ci["weight"]])
        except Exception:
            continue
        out.append({"ticker": t, "name": str(r[ci["name"]] or "").strip(),
                    "weight": w, "shares": float(r[ci.get("shares held", 6)] or 0),
                    "sector": str(r[ci["sector"]] or "").strip() if "sector" in ci else ""})
    out.sort(key=lambda x: -x["weight"])
    for i, x in enumerate(out):
        x["rank"] = i + 1
    return {"as_of": as_of, "rows": out}


def qqq_holdings():
    s = fetch(QQQ_URL, timeout=30)
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", s, re.S)
    out = []
    for tr in trs:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        csv = [re.sub(r"<[^>]+>", "", c).strip() for c in cells]
        if len(csv) >= 4 and re.match(r"^\d+$", csv[0]):
            try:
                w = float(csv[3].replace("%", "").replace(",", ""))
            except Exception:
                continue
            out.append({"rank": int(csv[0]), "ticker": csv[1].upper(), "name": csv[2],
                        "weight": w})
    if len(out) < 10:
        raise RuntimeError("qqq holdings parse got %d rows" % len(out))
    as_of = None
    m = re.search(r"As of\s*([A-Za-z]+ \d{1,2}, \d{4})", s)
    if m:
        as_of = m.group(1)
    return {"as_of": as_of, "rows": out, "coverage": "top %d only (provider page truncates)" % len(out)}


# ---------- prices ----------
def price_rows(sym):
    try:
        j = json.loads(fetch(SA_HIST % sym, timeout=20))
        rows = [[d["t"], float(d.get("a") or d.get("c"))]
                for d in (j.get("data") or [])
                if d.get("t") and (d.get("a") or d.get("c"))]
        rows.sort(key=lambda x: x[0])
        if len(rows) > 20:
            return rows
    except Exception:
        pass
    sys.path.insert(0, str(WS))
    import markets_data as md  # yahoo fallback
    r = md.yahoo(sym, "2y", "1d")
    if not r:
        raise RuntimeError("no prices " + sym)
    return r


def load_prices(tickers):
    cache = {}
    try:
        cache = json.loads(PXFILE.read_text())
    except Exception:
        cache = {}
    rows = cache.get("rows") or {}
    last = cache.get("last") or ""
    today = dt.date.today().isoformat()
    stale = last != today
    need = [t for t in tickers if t not in rows or len(rows[t]) < 600 or stale]
    fetched = 0
    for t in need:
        try:
            rows[t] = price_rows(t)
            fetched += 1
        except Exception as e:
            print("price miss", t, e)
    PXFILE.write_text(json.dumps({"last": today, "rows": rows}))
    print("prices: %d cached, %d fetched" % (len(rows), fetched))
    return rows


def close_on(rows, day):
    """Last close on or before ISO day."""
    best = None
    for d, v in rows:
        if d <= day:
            best = v
        else:
            break
    return best


# ---------- SEC fundamentals ----------
def sec_fundamentals(tickers):
    try:
        cache = json.loads(FUND.read_text())
    except Exception:
        cache = {}
    try:
        smap = json.loads(SEC_JSON.read_text())
    except Exception:
        smap = None
    if not smap:
        try:
            smap = json.loads(fetch("https://www.sec.gov/files/company_tickers.json", ua=UA_SEC))
            SEC_JSON.write_text(json.dumps(smap))
        except Exception:
            smap = {}
    cik = {}
    for v in (smap or {}).values():
        if isinstance(v, dict) and v.get("ticker"):
            cik[str(v["ticker"]).upper()] = str(v.get("cik_str", "")).zfill(10)

    REV_TAGS = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"]
    OI_TAGS = ["OperatingIncomeLoss"]

    def quarterlies(facts, tags):
        """Pick the tag with the most recent quarterly facts (tags get retired
        over time: NVDA moved from RevenueFromContractWithCustomer... to Revenues)."""
        best, best_end = {}, ""
        for tag in tags:
            node = (facts.get("us-gaap") or {}).get(tag)
            if not node:
                continue
            vals = (node.get("units") or {}).get("USD") or []
            q = {}
            for v in vals:
                if not v.get("start") or not v.get("end"):
                    continue
                s = dt.date.fromisoformat(v["start"])
                e = dt.date.fromisoformat(v["end"])
                if 60 <= (e - s).days <= 100:          # ~one quarter
                    q[e.isoformat()] = float(v["val"])
            if len(q) >= 8 and max(q) > best_end:
                best, best_end = q, max(q)
        return best

    out = dict(cache)
    for t in tickers:
        c = out.get(t)
        if c and c.get("ok") and c.get("fetched") == dt.date.today().isoformat():
            continue
        try:
            if t not in cik or not cik[t] or cik[t] == "0000000000":
                out[t] = {"ok": False, "why": "no SEC CIK for ticker"}
                continue
            facts = json.loads(fetch("https://data.sec.gov/api/xbrl/companyfacts/CIK%s.json" % cik[t],
                                     ua=UA_SEC, timeout=30))
            usf = facts.get("facts") or facts
            rev = quarterlies(usf, REV_TAGS)
            oi = quarterlies(usf, OI_TAGS)
            if len(rev) < 8:
                out[t] = {"ok": False, "why": "no quarterly revenue facts"}
                continue
            ends = sorted(rev)[-8:]
            ttm = sum(rev[d] for d in ends[-4:])
            ttm_prev = sum(rev[d] for d in ends[:4])
            rec = {"ok": True, "fetched": dt.date.today().isoformat(),
                   "rev_ttm": ttm, "rev_ttm_prev": ttm_prev,
                   "rev_growth": (ttm / ttm_prev - 1) * 100 if ttm_prev else None,
                   "last_quarter_end": ends[-1]}
            if len(oi) >= 8:
                oe = sorted(oi)[-8:]
                om = sum(oi[d] for d in oe[-4:]) / ttm * 100 if ttm else None
                om_prev = sum(oi[d] for d in oe[:4]) / ttm_prev * 100 if ttm_prev else None
                rec["op_margin"] = om
                rec["op_margin_prev"] = om_prev
                rec["op_margin_delta_pp"] = (om - om_prev) if (om is not None and om_prev is not None) else None
            rec["revisions"] = None      # no free analyst-revision feed
            out[t] = rec
        except Exception as e:
            out[t] = {"ok": False, "why": str(e)[:120]}
    FUND.write_text(json.dumps(out))
    return out


# ---------- computation ----------
def quarter_ends(today=None):
    today = today or dt.date.today()
    ends = []
    y = today.year
    for yy in (y - 1, y):
        for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
            dd = dt.date(yy, m, d)
            if dd < today:
                ends.append(dd.isoformat())
    return ends[-5:]


PORT = DIR / "portfolio.json"


BOOK_TICKERS = ["NVDA", "AVGO", "META", "TSM", "LLY"]


def _fx():
    """Live USD/SGD from open.er-api.com, cached in memory/weight_velocity/fx.json.
    Non-fatal: on fetch failure the previous cached rate is used; no cache -> None."""
    f = DIR / "fx.json"
    try:
        old = json.loads(f.read_text())
    except Exception:
        old = {}
    try:
        req = urllib.request.Request("https://open.er-api.com/v6/latest/USD",
                                     headers={"User-Agent": "OrphanCrawl dashboard"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode())
        rate = (d.get("rates") or {}).get("SGD")
        if rate:
            out = {"usdsgd": float(rate), "fetched": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "as_of": d.get("time_last_update_utc"), "source": "open.er-api.com"}
            f.write_text(json.dumps(out, indent=2))
            return out
    except Exception as e:
        print("fx fetch failed, using cache:", e)
    return old or {}


def _port():
    try:
        return json.loads(PORT.read_text())
    except Exception:
        return {}


def _book(px):
    """Share counts from portfolio.json x latest close = sleeve market value. No account values needed."""
    p = _port()
    sh = p.get("shares") or {}
    if not sh:
        return None
    out, sleeve = [], 0.0
    for t in BOOK_TICKERS:
        n = sh.get(t)
        if n is None:
            continue
        px_last = (px.get(t) or [[None, None]])[-1]
        mv = (n * px_last[1]) if (n and px_last[1]) else 0.0
        sleeve += mv
        out.append({"ticker": t, "shares": n, "price": px_last[1], "price_date": px_last[0],
                    "mv": round(mv, 2)})
    cash = None
    if sh.get("SGOV"):
        c = (px.get("SGOV") or [[None, None]])[-1]
        cash = {"ticker": "SGOV", "shares": sh["SGOV"], "price": c[1], "price_date": c[0],
                "mv": round(sh["SGOV"] * c[1], 2) if c[1] else None}
    for r in out:
        r["w_sleeve"] = round(100.0 * r["mv"] / sleeve, 1) if sleeve else None
    total_mv = round(sleeve + ((cash or {}).get("mv") or 0), 2)
    # Other liquid cash: the residual of the declared total after equity and SGOV
    # (Hz 2026-12-26: "Add other cash row (or liquid cash)"). An explicit
    # other_cash value in portfolio.json wins over the derived residual.
    _oc = p.get("other_cash")
    _oc_src = None
    if _oc is not None:
        _oc_src = "set in portfolio.json"
    elif p.get("total_account_value"):
        _oc = round(max(0.0, float(p["total_account_value"]) - total_mv), 2)
        _oc_src = "declared total - equity - SGOV"
    return {"positions": out, "sleeve_mv": round(sleeve, 2), "shares_as_of": p.get("as_of"),
            "cash": cash, "total_mv": total_mv,
            "other_cash_mv": (round(float(_oc), 2) if _oc is not None else None),
            "other_cash_source": _oc_src,
            "filled": [r["ticker"] for r in out if r["mv"] > 0]}


def _exposure(v_spy, v_qqq, book=None):
    """Exposure = equity market value (incl. any leverage notional) / total account value.
    Account figures come from memory/weight_velocity/portfolio.json (Hz fills it; null = not set)."""
    ex = {"vol20_spy": round(v_spy, 1) if v_spy else None,
          "vol20_qqq": round(v_qqq, 1) if v_qqq else None,
          "ratio": None, "assignment_exposure": None,
          "ratio_note": "not set — fill memory/weight_velocity/portfolio.json (total account value, cash/SGOV, short-put notional)"}
    p = _port()
    bk = book or {}
    tot = p.get("total_account_value") or bk.get("total_mv")
    eq = p.get("equity_market_value") or bk.get("sleeve_mv")
    sp = p.get("short_put_notional")
    ex["total_account_value"] = round(tot, 2) if tot else None
    ex["equity_mv"] = round(eq, 2) if eq else None
    ex["cash_mv"] = (bk.get("cash") or {}).get("mv")
    ex["total_source"] = ("declared in portfolio.json" if p.get("total_account_value")
                          else "equity + SGOV only (no other cash, no margin)")
    if tot and eq:
        r = eq / tot
        cap = "above 1.2x hard ceiling" if r > 1.2 else ("above 1.1x normal max" if r > 1.1 else "within 1.1x")
        ex["ratio"] = round(r, 2)
        ex["equity_mv_used"] = round(eq, 2)
        ex["ratio_note"] = ("%s as of %s (normal max 1.1x, hard ceiling 1.2x with approval; ceiling is not a target)"
                            % (cap, p.get("as_of") or "date not given"))
    if tot and sp is not None:
        ex["assignment_exposure"] = round(sp / tot, 3)
    try:
        fx = _fx()
    except Exception:
        fx = {}
    if fx.get("usdsgd") and tot:
        ex["usdsgd"] = round(float(fx["usdsgd"]), 4)
        ex["usdsgd_date"] = fx.get("as_of") or fx.get("fetched")
        ex["usdsgd_source"] = fx.get("source")
        ex["sgd_total"] = round(tot * float(fx["usdsgd"]), 0)
    return ex


ADDITIONS = ["SPCX"]


def _additions(px, qqq_by, spy_by, stats, rret):
    """Index additions at significant weight: current weight + whether the name is
    still being accumulated (4q rel weight, quarters up, rel return) or is too young
    for a 4q window (then since-listing relative return is shown instead)."""
    out = []
    qrows = px.get("QQQ") or []
    for t in ADDITIONS:
        q = qqq_by.get(t)
        rows = px.get(t) or []
        st = stats(t, "QQQ") if rows else {}
        hist = len(rows)
        listed = rows[0][0] if rows else None
        since = None
        if rows and qrows:
            a, b = rows[0][1], rows[-1][1]
            qb, qa = close_on(qrows, listed), qrows[-1][1]
            if a and b and qb and qa:
                since = round(((b / a) / (qa / qb) - 1) * 100, 1)
        rw = st.get("rel_w_4q")
        qr = st.get("quarters_rising")
        r4 = st.get("rel_ret_vs_QQQ")
        r1q = rret(t, "QQQ", 63) if rows else None
        r1m = rret(t, "QQQ", 21) if rows else None
        if rw is not None:
            rising = rw > 0
            trend = "rising" if (rw > 0 and (qr or 0) >= 3) else ("up, choppy" if rw > 0 else "falling")
        elif r1q is not None:
            rising = r1q > 0
            trend = "rising since listing" if r1q > 0 else "falling since listing"
        else:
            rising = None
            trend = "too new"
        out.append({"ticker": t, "qqq_w": q["weight"] if q else None, "qqq_rank": q["rank"] if q else None,
                    "in_spy": t in spy_by, "rel_w_4q": round(rw, 1) if rw is not None else None,
                    "quarters_rising": qr, "rel_ret_4q": round(r4, 1) if r4 is not None else None,
                    "rel_ret_1q": round(r1q, 1) if r1q is not None else None,
                    "rel_ret_1m": round(r1m, 1) if r1m is not None else None,
                    "since_listing_rel": since, "listed": listed, "history_days": hist,
                    "rising": rising, "trend": trend})
    return out


def main():
    today = dt.date.today()
    spy = spy_holdings()
    qqq = qqq_holdings()
    qends = quarter_ends(today)
    spy_top = spy["rows"][:SPY_TOP_N]
    uni = [x["ticker"] for x in spy_top] + [x["ticker"] for x in qqq["rows"]]
    uni += CORE + [CANDIDATE, "SPCX", "SPY", "QQQ", "SGOV", "SOXX"]
    uni = sorted(set(uni))
    px = load_prices(uni)

    # price-driven weight proxy per quarter-end (constant current share counts)
    spy_shares = {x["ticker"]: x["shares"] for x in spy_top if x["shares"]}
    def w_series(shares, sym_for_idx):
        out = {}
        for qd in qends:
            vals = {}
            for t, sh in shares.items():
                c = close_on(px.get(t) or [], qd)
                if c:
                    vals[t] = sh * c
            tot = sum(vals.values())
            if not tot:
                continue
            out[qd] = {t: v / tot * 100 for t, v in vals.items()}
        return out

    spy_w = w_series(spy_shares, "SPY")
    qqq_shares = {}
    for x in qqq["rows"]:
        rows = px.get(x["ticker"]) or []
        c = close_on(rows, qends[-1])
        # provider gives shares? not in parsed table -> derive from weight & price
        qqq_shares[x["ticker"]] = None
    qqq_px = {}
    if len(qends) == 5:
        q0 = qends[0]
        for qd in qends:
            vals = {}
            for x in qqq["rows"]:
                t = x["ticker"]
                cv = close_on(px.get(t) or [], qd)
                if cv:
                    vals[t] = x["weight"] * cv / (close_on(px.get(t) or [], qends[-1]) or 1)
            tot = sum(vals.values())
            qqq_px[qd] = {t: v / tot * 100 for t, v in vals.items()} if tot else {}
    else:
        qqq_px = {qends[-1]: {x["ticker"]: x["weight"] for x in qqq["rows"]}}

    idx_ret = {}
    for sym in ("SPY", "QQQ"):
        r = px.get(sym) or []
        a, b = close_on(r, qends[0]), close_on(r, qends[-1])
        idx_ret[sym] = (b / a - 1) * 100 if (a and b) else None

    def w_series_pts(ticker):
        """Weight proxy series across the five quarter-ends (SPY first, else QQQ)."""
        for src in (spy_w, qqq_px):
            ws = [src.get(q, {}).get(ticker) for q in qends]
            if all(v is not None for v in ws):
                return ws
        return None

    def q_deltas(ticker):
        ws = w_series_pts(ticker)
        if not ws:
            return None
        return [((ws[i] / ws[i - 1] - 1) * 100 if ws[i - 1] else None) for i in range(1, len(ws))]

    def stats(ticker, bench):
        r = px.get(ticker) or []
        a, b = close_on(r, qends[0]), close_on(r, qends[-1])
        ret = (b / a - 1) * 100 if (a and b) else None
        relret = None
        if ret is not None and idx_ret.get(bench) is not None:
            relret = ((1 + ret / 100) / (1 + idx_ret[bench] / 100) - 1) * 100
        s, rising, prev = None, None, None
        if ticker in (spy_w.get(qends[0]) or {}):
            ws = [spy_w.get(q, {}).get(ticker) for q in qends]
            if all(v is not None for v in ws):
                s = (ws[-1] / ws[0] - 1) * 100 if ws[0] else None
                rising = sum(1 for i in range(1, 5) if ws[i] > ws[i - 1])
        if s is None and ticker in (qqq_px.get(qends[0]) or {}):
            ws = [qqq_px.get(q, {}).get(ticker) for q in qends]
            if all(v is not None for v in ws):
                s = (ws[-1] / ws[0] - 1) * 100 if ws[0] else None
                rising = sum(1 for i in range(1, 5) if ws[i] > ws[i - 1])
        return {"ret_4q": ret, "rel_ret_vs_" + bench: relret,
                "rel_w_4q": s, "quarters_rising": rising}

    def rret(t, b, n):
        """Relative return vs a benchmark over n trading days (1M=21, 1Q=63, 4Q=252)."""
        r, rb = px.get(t) or [], px.get(b) or []
        if len(r) < n + 1 or len(rb) < n + 1:
            return None
        a, c = r[-1 - n][1], r[-1][1]
        ab, cb = rb[-1 - n][1], rb[-1][1]
        if not (a and c and ab and cb):
            return None
        return ((c / a) / (cb / ab) - 1) * 100

    spy_by = {x["ticker"]: x for x in spy["rows"]}
    qqq_by = {x["ticker"]: x for x in qqq["rows"]}

    # candidate universe for the screen: SPY top N + QQQ top 25
    cands = []
    for x in spy_top:
        st = stats(x["ticker"], "SPY")
        if st["rel_w_4q"] is None:
            continue
        s = st["rel_w_4q"]
        if st.get("quarters_rising") is not None and s >= 25 and st["quarters_rising"] >= 3:
            cands.append({"ticker": x["ticker"], "name": x["name"], "where": "SPY",
                          "sector": x.get("sector", ""),
                          "spy_w": round(x["weight"], 3), "spy_rank": x["rank"],
                          "qqq_w": round(qqq_by[x["ticker"]]["weight"], 3) if x["ticker"] in qqq_by else None,
                          "qqq_rank": qqq_by[x["ticker"]]["rank"] if x["ticker"] in qqq_by else None,
                          "rel_w_4q": round(s, 1), "quarters_rising": st["quarters_rising"],
                          "rel_ret": round(st["rel_ret_vs_SPY"], 1) if st["rel_ret_vs_SPY"] is not None else None})
    for x in qqq["rows"]:
        if x["ticker"] in [c["ticker"] for c in cands]:
            continue
        st = stats(x["ticker"], "QQQ")
        if st["rel_w_4q"] is None:
            continue
        s = st["rel_w_4q"]
        if st.get("quarters_rising") is not None and s >= 25 and st["quarters_rising"] >= 3:
            cands.append({"ticker": x["ticker"], "name": x["name"], "where": "QQQ",
                          "sector": (spy_by.get(x["ticker"]) or {}).get("sector", ""),
                          "spy_w": round(spy_by[x["ticker"]]["weight"], 3) if x["ticker"] in spy_by else None,
                          "spy_rank": spy_by[x["ticker"]]["rank"] if x["ticker"] in spy_by else None,
                          "qqq_w": round(x["weight"], 3), "qqq_rank": x["rank"],
                          "rel_w_4q": round(s, 1), "quarters_rising": st["quarters_rising"],
                          "rel_ret": round(st["rel_ret_vs_QQQ"], 1) if st["rel_ret_vs_QQQ"] is not None else None})
    cands.sort(key=lambda c: -(c["rel_w_4q"] or 0))

    # business confirmation for shortlist candidates + core
    short_tk = [c["ticker"] for c in cands[:12]] + CORE + [CANDIDATE]
    fund = sec_fundamentals(short_tk)

    def confirm(t):
        f = fund.get(t) or {}
        n, bits = 0, []
        if f.get("ok"):
            rg = f.get("rev_growth")
            if rg is not None and rg > 0:
                n += 1
                bits.append("rev +%.0f%% TTM" % rg)
            d = f.get("op_margin_delta_pp")
            if d is not None and d > 0:
                n += 1
                bits.append("op margin +%.1fpp" % d)
        return n, bits, f

    shortlist = []
    for c in cands[:12]:
        n, bits, f = confirm(c["ticker"])
        c2 = dict(c)
        c2["confirmations"] = n
        c2["confirm_bits"] = bits
        c2["rev_growth"] = f.get("rev_growth") if f.get("ok") else None
        c2["op_margin_delta_pp"] = f.get("op_margin_delta_pp") if f.get("ok") else None
        c2["role"] = ("core challenger" if n >= 2 else "monitor")
        c2["indices"] = ("SPY+QQQ" if (c.get("spy_w") and c.get("qqq_w")) else
                         ("SPY" if c.get("spy_w") else ("QQQ" if c.get("qqq_w") else "—")))
        # replacement-likelihood score (0-1, stated weights): flow 60% + business 25% + dual-index breadth 15%
        c2["repl_score"] = round(0.60 * min((c.get("rel_w_4q") or 0) / 200.0, 1.0)
                                 + 0.25 * (n / 2.0)
                                 + 0.15 * (1.0 if c2["indices"] == "SPY+QQQ" else 0.0), 3)
        c2["flag"] = ("check addition/spinoff — proxy may overstate" if (c.get("rel_w_4q") or 0) > 200 else "")
        shortlist.append(c2)
    shortlist = shortlist[:10]
    # replacement-likelihood ranking: most likely replacement at the top (both indices weighted)
    shortlist.sort(key=lambda s: (-(s.get("repl_score") or 0), -(s.get("rel_w_4q") or 0)))
    _cc = 0
    for s in shortlist:
        if s["confirmations"] >= 2:
            if _cc < 3:
                s["role"] = "core challenger"
                _cc += 1
            else:
                s["role"] = "satellite candidate"
        else:
            s["role"] = "monitor"

    def vol20(t):
        r = px.get(t) or []
        cl = [v for _, v in r][-21:]
        if len(cl) < 21:
            return None
        rets = [cl[i] / cl[i - 1] - 1 for i in range(1, len(cl))]
        m = sum(rets) / len(rets)
        var = sum((x - m) ** 2 for x in rets) / (len(rets) - 1)
        return (var ** 0.5) * (252 ** 0.5) * 100

    core = []
    for t in CORE + [CANDIDATE]:
        st = stats(t, "SPY")
        n, bits, f = confirm(t)
        w_now = (spy_w.get(qends[-1]) or {}).get(t)
        w_prev = (spy_w.get(qends[-2]) or {}).get(t) if len(qends) > 1 else None
        q_rising = st.get("quarters_rising")
        verdict = "monitor"
        if q_rising is not None:
            verdict = "rising" if q_rising >= 3 else ("weakening" if q_rising <= 1 else "stable")
        core.append({
            "ticker": t, "name": (spy_by.get(t) or {}).get("name") or (qqq_by.get(t) or {}).get("name") or t,
            "in_spy": t in spy_by, "in_qqq": t in qqq_by,
            "spy_w": round(spy_by[t]["weight"], 3) if t in spy_by else None,
            "spy_rank": spy_by[t]["rank"] if t in spy_by else None,
            "qqq_w": round(qqq_by[t]["weight"], 3) if t in qqq_by else None,
            "qqq_rank": qqq_by[t]["rank"] if t in qqq_by else None,
            "rel_w_4q": round(st["rel_w_4q"], 1) if st["rel_w_4q"] is not None else None,
            "rel_ret_vs_spy": round(st["rel_ret_vs_SPY"], 1) if st["rel_ret_vs_SPY"] is not None else None,
            "quarters_rising": q_rising,
            "verdict": verdict,
            "confirmations": n, "confirm_bits": bits,
            "rev_growth": f.get("rev_growth") if f.get("ok") else None,
            "op_margin_delta_pp": f.get("op_margin_delta_pp") if f.get("ok") else None,
            "vol20": round(vol20(t), 1) if vol20(t) else None,
            "bench": ("SOXX" if t == "TSM" else ("SPY" if t in spy_by else "QQQ")),
            "rel_ret_1m": round(rret(t, "SOXX" if t == "TSM" else ("SPY" if t in spy_by else "QQQ"), 21) or 0, 1)
                          if rret(t, "SOXX" if t == "TSM" else ("SPY" if t in spy_by else "QQQ"), 21) is not None else None,
            "rel_ret_1q": round(rret(t, "SOXX" if t == "TSM" else ("SPY" if t in spy_by else "QQQ"), 63) or 0, 1)
                          if rret(t, "SOXX" if t == "TSM" else ("SPY" if t in spy_by else "QQQ"), 63) is not None else None,
            "rel_ret_4q": round(rret(t, "SOXX" if t == "TSM" else ("SPY" if t in spy_by else "QQQ"), 252) or 0, 1)
                          if rret(t, "SOXX" if t == "TSM" else ("SPY" if t in spy_by else "QQQ"), 252) is not None else None,
            "w_now": round(w_now, 3) if w_now else None,
            "w_last_q": round(w_prev, 3) if w_prev else None,
            "q_deltas": [round(x, 1) if x is not None else None for x in (q_deltas(t) or [])],
            "last_two_neg": (bool(q_deltas(t)) and len(q_deltas(t)) >= 4
                             and all((x is not None and x < 0) for x in q_deltas(t)[-2:])),
        })

    _ind = industries(sorted({s["ticker"] for s in shortlist} | set(CORE) | {CANDIDATE}))
    for _x in shortlist + core:
        _x["industry"] = _ind.get(_x["ticker"], "")
    state = {
        "as_of": today.isoformat(),
        "data_dates": {"spy_holdings": spy["as_of"], "qqq_holdings": qqq["as_of"] or "latest",
                       "prices": (px.get("SPY") or [[None]])[-1][0]},
        "quarter_ends": qends,
        "method": "Relative weight change = price-driven index weight at the last quarter-end vs four quarters earlier, "
                  "using current shares held x price over the covered universe. Index additions, reconstitutions and "
                  "share issuance are not in the proxy; they are reported separately.",
        "coverage": {"spy_top_n": SPY_TOP_N,
                     "spy_weight_covered": round(sum(x["weight"] for x in spy_top), 1),
                     "qqq": qqq["coverage"]},
        "index_returns_4q": {k: (round(v, 1) if v is not None else None) for k, v in idx_ret.items()},
        "screen": {"threshold_rel_w": 25, "min_quarters_rising": 3, "passed": len(cands)},
        "shortlist": shortlist,
        "core": core,
        "index_additions": _additions(px, qqq_by, spy_by, stats, rret),
        "qqq_top_not_spy": [{"ticker": x["ticker"], "name": x["name"], "qqq_w": x["weight"],
                             "qqq_rank": x["rank"]} for x in qqq["rows"] if x["ticker"] not in spy_by],
        "book": _book(px),
        "exposure": _exposure(vol20("SPY"), vol20("QQQ"), _book(px)),
        "limitations": [
            "QQQ weights available for the top 25 constituents only (provider page truncates); the QQQ screen therefore covers ~25 names. Accepted as interim coverage by Hz, 2026-12-26.",
            "Weight history before today is a price-driven proxy (constant current share counts): a stock added to the index or issued shares shows a step the proxy misses.",
            "Earnings revisions unavailable (no free analyst-estimate feed); business confirmation uses revenue growth and operating-margin change only. Accepted as interim by Hz, 2026-12-26.",
            "Book = share counts from memory/weight_velocity/portfolio.json x latest close; options, cash and margin are not included, so the sleeve value is the equity leg only. Total account value is not stored here, so the exposure ratio (1.1x / 1.2x check) stays blank until the account figures are filled in.",
            "TSM is a foreign private issuer (20-F, annual) with no quarterly XBRL in the SEC company-facts feed — its business confirmation is unavailable and the read is relative return vs SPY only.",
        ],
    }
    STATE.write_text(json.dumps(state, indent=1))
    print("wrote", STATE)
    print("core:", [(c["ticker"], c["rel_w_4q"], c["quarters_rising"], c["verdict"]) for c in core])
    print("shortlist:", [(c["ticker"], c["rel_w_4q"], c["quarters_rising"], c["confirmations"]) for c in shortlist])


if __name__ == "__main__":
    main()
