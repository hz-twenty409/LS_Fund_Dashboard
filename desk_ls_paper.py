#!/usr/bin/env python3
"""Desk long/short paper sleeves - $10k per strategy (Hz 2026-12-21).

Reads the illustrative baskets in memory/desk_anchors/config.json (A1 thematic
chips vs neoclouds, A2 quality/junk, A3 130/30), marks them daily from Yahoo
closes and writes the paper ledger to memory/desk_ls/paper.json.
Paper only: no orders, no live capital, gross of costs and borrow.
"""
import json, pathlib, datetime, urllib.request

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
DIR = WS / "memory/desk_ls"
CFG = WS / "memory/desk_anchors/config.json"
PRICES = WS / "memory/desk_anchors/prices.json"
OUT = DIR / "paper.json"
START = "2026-12-21"
CAP = 10000.0
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
TODAY = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()


def load(p, default=None):
    try:
        return json.loads(pathlib.Path(p).read_text())
    except Exception:
        return default


def fetch(sym):
    import sys as _sys
    _sys.path.insert(0, "/home/hanzhong/.openclaw/workspace")
    import markets_data as _md
    return [[d, float(v)] for d, v in _md.yahoo(sym, "2y", "1d")]


def get_prices(syms):
    cache = load(PRICES, {}) or {}
    changed = False
    for s in syms:
        c = cache.get(s)
        if c and c.get("date") == TODAY:
            continue
        try:
            cache[s] = {"date": TODAY, "rows": fetch(s)}
            changed = True
        except Exception as e:
            print("WARN fetch", s, e)
    if changed:
        PRICES.write_text(json.dumps(cache))
    return cache


def series(a, px, start):
    syms = list(a["longs"]) + list(a["shorts"])
    maps = {s: dict((px.get(s) or {}).get("rows") or []) for s in syms}
    if any(not m for m in maps.values()):
        return []
    all_days = sorted(set.intersection(*[set(m) for m in maps.values()]))
    days = [d for d in all_days if d >= start]
    prior = [d for d in all_days if d <= start]
    if not days:
        if not prior:
            return []
        base = {s: maps[s][prior[-1]] for s in syms}
        return [[start, 1.0]]
    base = {s: maps[s][days[0]] for s in syms}
    out = [[start, 1.0]] if days[0] != start else []
    for d in days:
        lr = sum(w * (maps[s][d] / base[s] - 1) for s, w in a["longs"].items())
        sr = sum(w * (maps[s][d] / base[s] - 1) for s, w in a["shorts"].items())
        out.append([d, 1.0 + a["long_gross"] * lr - a["short_gross"] * sr])
    return out


def main():
    cfg = load(CFG) or {}
    anchors = cfg.get("anchors") or {}
    syms = sorted(set([s for a in anchors.values() for s in list(a["longs"]) + list(a["shorts"])]))
    px = get_prices(syms)
    DIR.mkdir(parents=True, exist_ok=True)
    old = load(OUT) or {}
    sleeves, rows_by_date = [], {}
    for key, a in anchors.items():
        ser = series(a, px, START)
        if not ser and old:
            o = next((x for x in old.get("sleeves", []) if x.get("key") == key), None)
            ser = o.get("daily") if o else []
        daily = [[d, round(CAP * v, 2)] for d, v in ser]
        sleeves.append({"key": key, "label": a.get("label", key), "longs": a["longs"], "shorts": a["shorts"],
                        "long_gross": a.get("long_gross", 1), "short_gross": a.get("short_gross", 0.5),
                        "daily": daily})
        for d, eq in daily:
            rows_by_date.setdefault(d, {})[a.get("label", key)] = round(eq - CAP, 2)
    rows = []
    for d in sorted(rows_by_date):
        pnls = rows_by_date[d]
        tot = sum(pnls.values())
        rows.append({"date": d, "pnl": round(tot, 2), "equity": round(CAP * len(sleeves) + tot, 2), "sleeves": pnls})
    out = {"start": START, "generated": TODAY, "per_sleeve": CAP, "capital": CAP * len(sleeves),
           "sleeves": sleeves, "rows": rows}
    OUT.write_text(json.dumps(out, indent=1))
    print("desk_ls wrote", OUT, "sleeves", len(sleeves), "rows", len(rows),
          "equity", rows[-1]["equity"] if rows else None)


if __name__ == "__main__":
    main()
