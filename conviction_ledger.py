#!/usr/bin/env python3
"""conviction_ledger.py — the conviction book ledger + IC tracker (zero-LLM, mechanical).

Hz 2026-12-25: "narrow the basket, concentrate and just long?" and "Build the
conviction ledger".

This is the ledger that makes the concentration question measurable: every
high-conviction idea is recorded at entry (ticker, direction, conviction level,
thesis, catalyst, kill criteria, horizon), then marked forward against SPY by
this script. The IC tracker then measures whether our top convictions actually
rank ahead of the rest (Spearman rank correlation between conviction rank and
forward excess return) — the 4x-IC test from the concentration note.

Storage: memory/conviction/ledger.json  (entries), memory/conviction/ic.json
Usage:
  python3 conviction_ledger.py add --ticker NVDA --direction long --conviction high \
      --thesis "..." --catalyst "..." --kill "..." --entry 185.20 --date 2026-12-25 \
      --horizon 63 --source deepvaluebagger
  python3 conviction_ledger.py list
  python3 conviction_ledger.py mark      # fetch closes, mark forward returns vs SPY, compute IC
  python3 conviction_ledger.py ic        # print the IC summary only
"""
import argparse, datetime, json, pathlib, statistics, sys, urllib.request

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
DIR = WS / "memory/conviction"
LEDGER = DIR / "ledger.json"
ICFILE = DIR / "ic.json"
PRICES = DIR / "prices.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
TODAY = datetime.date.today().isoformat()


def load(p, default):
    try:
        return json.loads(pathlib.Path(p).read_text())
    except Exception:
        return default


def save(p, obj):
    pathlib.Path(p).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(p).write_text(json.dumps(obj, indent=1))


def closes(ticker):
    """Cached daily closes from Yahoo chart API; cache per ticker, refreshed once a day."""
    cache = load(PRICES, {})
    c = cache.get(ticker)
    if c and c.get("date") == TODAY and c.get("rows"):
        return [(d, float(v)) for d, v in c["rows"]]
    url = ("https://query2.finance.yahoo.com/v8/finance/chart/" + ticker +
           "?range=5y&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        j = json.loads(r.read().decode())
    res = j["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q.get("close")
    rows = []
    for i, t in enumerate(ts):
        v = adj[i] if adj else None
        if v is None:
            continue
        d = datetime.datetime.fromtimestamp(t, datetime.timezone.utc).date().isoformat()
        rows.append([d, round(float(v), 4)])
    cache[ticker] = {"date": TODAY, "rows": rows}
    save(PRICES, cache)
    return [(d, float(v)) for d, v in rows]


def add(a):
    led = load(LEDGER, {"entries": []})
    e = {
        "id": "cv-" + str(len(led["entries"]) + 1).zfill(3),
        "ticker": a.ticker.upper(), "direction": a.direction, "conviction": a.conviction,
        "thesis": a.thesis, "catalyst": a.catalyst, "kill": a.kill,
        "entry": a.entry, "entry_date": a.date or TODAY, "horizon": a.horizon,
        "source": a.source or "", "status": "open", "created": TODAY,
        # Hz 2026-12-25 (crowding review, tweaks 1-3): alpha is only claimable with a
        # written variant view; the alpha sleeve is capped at 5% of the book.
        "variant_view": a.variant_view or "", "required_growth": a.required_growth,
        "size_pct": a.size if a.size is not None else 1.0,
    }
    led["entries"].append(e)
    save(LEDGER, led)
    print("added", e["id"], e["ticker"], e["direction"], e["conviction"], "entry", e["entry"], e["entry_date"])


def mark():
    led = load(LEDGER, {"entries": []})
    spy = closes("SPY")
    marked = 0
    for e in led["entries"]:
        try:
            px = closes(e["ticker"])
        except Exception as exc:
            print("skip", e["id"], e["ticker"], "fetch failed:", str(exc)[:70]); continue
        i0 = next((i for i, (d, _) in enumerate(px) if d >= e["entry_date"]), None)
        if i0 is None:
            continue
        entry_px = e.get("entry") or px[i0][1]
        i1 = min(i0 + int(e.get("horizon") or 63), len(px) - 1)
        cur = px[i1][1]
        spy_i0 = next((i for i, (d, _) in enumerate(spy) if d >= e["entry_date"]), None)
        if spy_i0 is None:
            continue
        spy_i1 = min(spy_i0 + int(e.get("horizon") or 63), len(spy) - 1)
        ret = cur / entry_px - 1.0
        spy_ret = spy[spy_i1][1] / spy[spy_i0][1] - 1.0
        if e["direction"] == "short":
            ret = -ret
            spy_ret = -spy_ret
        e["fwd_ret_pct"] = round(ret * 100, 2)
        e["spy_ret_pct"] = round(spy_ret * 100, 2)
        e["excess_pct"] = round((ret - spy_ret) * 100, 2)
        e["asof"] = px[i1][0]
        e["days_used"] = i1 - i0
        e["status"] = "closed" if (i1 - i0) >= int(e.get("horizon") or 63) or i1 == len(px) - 1 else "open"
        marked += 1
    save(LEDGER, led)
    print("marked", marked, "of", len(led["entries"]))
    return ic(quiet=True)


def _rank(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        r = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            out[order[k]] = r
        i = j + 1
    return out


def spearman(x, y):
    if len(x) < 3:
        return None
    rx, ry = _rank(x), _rank(y)
    n = len(x)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = sum((a - mx) ** 2 for a in rx) ** 0.5
    dy = sum((b - my) ** 2 for b in ry) ** 0.5
    return num / (dx * dy) if dx > 0 and dy > 0 else None


ALPHA = DIR / "alpha.json"
RULES = {"alpha_cap_pct": 5.0, "require_variant_view": True,
         "note": "Exposure is judged against SPY/QQQ and claims no edge. Alpha may only be claimed for a sleeve of <=5% of the book, and every name in it needs a written variant view."}


def alpha():
    """Pre-registered alpha-sleeve check (Hz 2026-12-25, crowding review tweaks 1-3).

    An entry WITH a written variant view claims alpha and its size_pct counts against the
    5% cap. An entry without one is exposure: judged against SPY/QQQ, claims no edge.
    Status is PASS/FAIL on the cap only — one rule, computable, no judgement call.
    """
    led = load(LEDGER, {"entries": []})
    ents = led.get("entries") or []
    with_vv = [e for e in ents if (e.get("variant_view") or "").strip()]
    exposure = [e for e in ents if not (e.get("variant_view") or "").strip()]
    used = sum(float(e.get("size_pct") or 1.0) for e in with_vv)
    cap = float(RULES["alpha_cap_pct"])
    flags = []
    if used > cap:
        flags.append("FAIL alpha sleeve %.1f%% exceeds the %.1f%% cap" % (used, cap))
    out = {"generated": TODAY, "rules": RULES, "n_entries": len(ents),
           "n_alpha": len(with_vv), "n_exposure": len(exposure),
           "alpha_used_pct": round(used, 2), "cap_pct": cap,
           "alpha_names": [e.get("ticker") for e in with_vv],
           "exposure_names": [e.get("ticker") for e in exposure],
           "status": "PASS" if not flags else "FAIL", "flags": flags}
    save(ALPHA, out)
    print("alpha sleeve %.1f%% of %.1f%% cap | alpha names %d | exposure names %d | %s"
          % (used, cap, len(with_vv), len(exposure), out["status"]))
    return out


def ic(quiet=False):
    led = load(LEDGER, {"entries": []})
    closed = [e for e in led["entries"] if e.get("status") == "closed" and e.get("excess_pct") is not None]
    out = {"generated": TODAY, "n_entries": len(led["entries"]), "n_closed": len(closed)}
    lvl = {"high": 2, "medium": 1, "low": 0}
    if len(closed) >= 4:
        x = [lvl.get(str(e.get("conviction")), 1) for e in closed]
        y = [e["excess_pct"] for e in closed]
        out["spearman_ic"] = round(spearman(x, y), 3) if spearman(x, y) is not None else None
        out["mean_excess_pct"] = round(statistics.fmean(y), 2)
        out["n"] = len(closed)
        out["verdict"] = ("positive" if (out.get("spearman_ic") or 0) > 0.1 else "no evidence")
    else:
        out["spearman_ic"] = None
        out["n"] = len(closed)
        out["verdict"] = "insufficient: n=%d closed (need >=4)" % len(closed)
    save(ICFILE, out)
    if not quiet:
        print(json.dumps(out, indent=1))
    return out


def book():
    """Daily equal-weight conviction book vs SPY vs the neutral paper book (index 100)."""
    led = load(LEDGER, {"entries": []})
    ents = [e for e in led["entries"] if e.get("ticker")]
    out = {"generated": TODAY, "n": len(ents), "series": {}}
    if not ents:
        save(DIR / "book.json", out)
        print("book: no entries")
        return out
    px = {}
    for e in ents:
        try:
            px[e["id"]] = closes(e["ticker"])
        except Exception as exc:
            print("skip", e["id"], str(exc)[:70])
    dates = sorted(set(d for rows in px.values() for d, _ in rows if d >= min(e["entry_date"] for e in ents)))
    if len(dates) < 2:
        save(DIR / "book.json", out)
        print("book: too few dates")
        return out
    prev = {}
    eq, spy_eq = 100.0, 100.0
    spy = closes("SPY")
    sp = dict(spy)
    spy0 = next((p for d, p in spy if d >= dates[0]), None)
    conv_pts, spy_pts = [], []
    for i, d in enumerate(dates):
        active = [e for e in ents if e["entry_date"] <= d]
        rets_ = []
        for e in active:
            rows = px.get(e["id"]) or []
            j = next((k for k, (dd, _) in enumerate(rows) if dd == d), None)
            if j is None or j == 0:
                continue
            p0 = prev.get(e["id"]) or (dict(rows).get(rows[j - 1][0]) if j else None)
            p1 = rows[j][1]
            if p0:
                r_ = p1 / p0 - 1.0
                rets_.append(-r_ if e.get("direction") == "short" else r_)
            prev[e["id"]] = p1
        if i > 0 and rets_:
            eq *= 1.0 + sum(rets_) / len(rets_)
        if sp.get(d) and spy0:
            spy_eq = sp[d] / spy0 * 100.0
        conv_pts.append([d, round(eq, 3)])
        spy_pts.append([d, round(spy_eq, 3)])
    out["series"]["conviction"] = conv_pts
    out["series"]["spy"] = spy_pts
    # neutral sleeve book (paper marks), rebased to 100 at the first common date
    pap = load(WS / "memory/neutral/paper.json", {})
    rows_ = pap.get("rows") or []
    if rows_:
        base = (rows_[0].get("equity") or 0) / 100.0 or 1.0
        neu = [[r["date"], round((r.get("equity") or 0) / base, 3)] for r in rows_ if r.get("date") and r.get("equity")]
        out["series"]["neutral"] = neu
    save(DIR / "book.json", out)
    print("book: entries", len(ents), "dates", len(dates), "last conviction", conv_pts[-1][1])
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    ad = sub.add_parser("add")
    ad.add_argument("--ticker", required=True); ad.add_argument("--direction", default="long", choices=["long", "short"])
    ad.add_argument("--conviction", default="high", choices=["high", "medium", "low"])
    ad.add_argument("--thesis", default=""); ad.add_argument("--catalyst", default=""); ad.add_argument("--kill", default="")
    ad.add_argument("--entry", type=float, default=None); ad.add_argument("--date", default=None)
    ad.add_argument("--horizon", type=int, default=63); ad.add_argument("--source", default="")
    ad.add_argument("--variant-view", default="", help="what the market believes vs what you believe")
    ad.add_argument("--required-growth", type=float, default=None, help="growth the current price requires, %% p.a.")
    ad.add_argument("--size", type=float, default=None, help="sleeve weight %% (cap 5%% total for alpha)")
    sub.add_parser("list"); sub.add_parser("mark"); sub.add_parser("ic"); sub.add_parser("book"); sub.add_parser("alpha")
    a = ap.parse_args()
    if a.cmd == "add":
        add(a)
    elif a.cmd == "list":
        led = load(LEDGER, {"entries": []})
        for e in led["entries"]:
            print(e["id"], e["ticker"], e["direction"], e["conviction"], e["entry_date"], "entry", e["entry"],
                  e.get("excess_pct"), "%", e["status"], "|", (e.get("thesis") or "")[:60])
        if not led["entries"]:
            print("ledger empty — add with: python3 conviction_ledger.py add --ticker ... --thesis ...")
    elif a.cmd == "mark":
        mark()
    elif a.cmd == "ic":
        ic()
    elif a.cmd == "book":
        book()
    elif a.cmd == "alpha":
        alpha()


if __name__ == "__main__":
    main()
