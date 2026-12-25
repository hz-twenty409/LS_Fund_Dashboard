#!/usr/bin/env python3
"""crowding_check.py — the crowding check from the 2027 Fishing Spots review (tweak 3).

Rule: a name that sits near its 52-week high AND came from a widely promoted source
needs either a pullback or a written variant view before it can claim alpha.
This script only computes the price half (distance from 52w high, 1y return);
the source and the variant view live in memory/conviction/watchlist.json and the
conviction ledger. Writes memory/conviction/crowding.json.

Zero-LLM, never raises into the dashboard: if the price fetch is throttled the
rows keep whatever cached closes exist and price_ok is false.
"""
import datetime, json, pathlib, sys, urllib.request

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
sys.path.insert(0, str(WS))
WATCH = WS / "memory/conviction/watchlist.json"
NEUTRAL_PX = WS / "memory/neutral/prices.json"
CV_PX = WS / "memory/conviction/prices.json"
OUT = WS / "memory/conviction/crowding.json"
NEAR_HIGH_PCT = 5.0
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def sa_rows(sym):
    """Fallback closes from stockanalysis.com when Yahoo is throttled (2026-12-25).
    Returns ascending [[date, close], ...]; raises on no data."""
    url = "https://stockanalysis.com/api/symbol/s/" + sym + "/history?range=1Y"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as r:
        j = json.loads(r.read().decode())
    rows = [[d["t"], float(d.get("a") or d.get("c"))]
            for d in (j.get("data") or []) if d.get("t") and (d.get("a") or d.get("c"))]
    rows.sort(key=lambda x: x[0])
    if len(rows) < 20:
        raise RuntimeError("stockanalysis returned %d rows" % len(rows))
    return rows


def load(p, default=None):
    try:
        return json.loads(pathlib.Path(p).read_text())
    except Exception:
        return default


def rows_for(sym, cache):
    c = cache.get(sym)
    if c and c.get("rows"):
        return c["rows"], True
    other = (load(NEUTRAL_PX, {}) or {}).get(sym)
    if other and other.get("rows"):
        return other["rows"], True
    try:
        import markets_data as md
        r = md.yahoo(sym, "1y", "1d")
        if r:
            cache[sym] = {"date": datetime.date.today().isoformat(), "rows": r}
            return r, True
    except Exception as e:
        print("WARN fetch", sym, e)
    try:
        r = sa_rows(sym)
        if r:
            cache[sym] = {"date": datetime.date.today().isoformat(), "rows": r, "src": "stockanalysis"}
            return r, True
    except Exception as e:
        print("WARN fetch-fallback", sym, e)
    return [], False


def main():
    wl = load(WATCH, {}) or {}
    cache = load(CV_PX, {}) or {}
    changed = False
    rows, n_ok = [], 0
    for n in wl.get("names") or []:
        sym = n["ticker"]
        r, ok = rows_for(sym, cache)
        if ok:
            changed = True
        last = hi = ret1y = None
        if r:
            tail = r[-252:]
            last = float(tail[-1][1])
            hi = max(float(v) for _, v in tail)
            first = float(tail[0][1]) if tail else None
            ret1y = (last / first - 1) * 100 if first else None
            n_ok += 1
        from_high = (last / hi - 1) * 100 if (last and hi) else None
        rows.append({
            "ticker": sym, "bucket": n.get("bucket", ""), "source": n.get("source", ""),
            "why": n.get("why", ""), "look_again": n.get("look_again"),
            "required_growth": n.get("required_growth"),
            "last": round(last, 2) if last else None,
            "high_52w": round(hi, 2) if hi else None,
            "pct_from_high": round(from_high, 1) if from_high is not None else None,
            "ret_1y_pct": round(ret1y, 1) if ret1y is not None else None,
            "near_high": (from_high is not None and from_high >= -NEAR_HIGH_PCT),
            "needs_variant_view": (from_high is not None and from_high >= -NEAR_HIGH_PCT)
                                  and ("article" in ((n.get("bucket") or "") + " " + (n.get("source") or "")).lower()),
            "why_here": n.get("why", ""),
        })
    if changed:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(CV_PX).write_text(json.dumps(cache))
    out = {"generated": datetime.date.today().isoformat(), "near_high_pct": NEAR_HIGH_PCT,
           "rule": ("Near 52w high (within %.0f%%) + widely promoted source -> needs a pullback or a "
                    "written variant view before it can claim alpha." % NEAR_HIGH_PCT),
           "n_names": len(rows), "n_priced": n_ok, "rows": rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    print("crowding_check:", n_ok, "/", len(rows), "priced")
    return out


if __name__ == "__main__":
    main()
