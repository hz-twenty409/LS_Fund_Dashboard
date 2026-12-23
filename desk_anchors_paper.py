#!/usr/bin/env python3
"""desk_anchors_paper.py - forward paper book for the three long/short desk anchors (zero LLM).

Starts 2026-12-23 with $10,000 per anchor, daily rebalanced to the weights in
memory/desk_anchors/config.json (same math as desk_anchors.py's backtest).
Output: memory/desk_anchors/paper.json
"""
import datetime, json, pathlib, sys

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
sys.path.insert(0, str(WS))
import desk_anchors as DA

DIR = WS / "memory/desk_anchors"
OUT = DIR / "paper.json"
CFG = DIR / "config.json"
PAPER_START = "2026-12-23"
CAPITAL = 10000.0
TZ = datetime.timezone(datetime.timedelta(hours=8))


def main():
    cfg = json.loads(CFG.read_text())
    anchors = cfg["anchors"]
    syms = {"SPY"}
    for a in anchors.values():
        syms |= set(a["longs"]) | set(a.get("shorts") or {})
    cache = DA.fetch_prices(sorted(syms))

    closes = {}
    for s in syms:
        rows = cache[s]["rows"]
        closes[s] = dict(rows)

    # dates from PAPER_START onward where every constituent of an anchor has a close
    today = datetime.datetime.now(TZ).date().isoformat()
    state = {}
    if OUT.exists():
        try:
            state = json.loads(OUT.read_text())
        except Exception:
            state = {}
    if not state.get("rows"):
        state = {"start": PAPER_START, "capital": CAPITAL, "allocations": {}, "rows": []}

    anchors_out = {}
    for name, a in anchors.items():
        lw, sw = a["longs"], a.get("shorts") or {}
        asy = list(lw) + list(sw)
        lg = sum(lw.values()) or 1.0
        sg = sum(sw.values()) or 0.0
        wl = {s: v / lg * a.get("long_gross", 1.0) for s, v in lw.items()}
        ws = {s: v / (sg or 1.0) * a.get("short_gross", 0.0) for s, v in sw.items()} if sw else {}
        dates = sorted(set(closes[asy[0]]) & set().union(*[set(closes[s]) for s in asy[1:]]) if len(asy) > 1 else set(closes[asy[0]]))
        dates = [d for d in dates if d >= PAPER_START]
        if not dates:
            # no close on/after the paper start yet: open the book at the last available close (flat)
            dates = [dates_all[-1]] if (dates_all := sorted(set(closes[asy[0]]) & set().union(*[set(closes[s]) for s in asy[1:]])) if len(asy) > 1 else set(closes[asy[0]])) else []
            if not dates:
                continue
            flat = True
        else:
            flat = False
        if flat:
            rows = [{"date": dates[0], "ret_pct": 0.0, "equity": CAPITAL}]
            anchors_out[name] = {"label": a.get("label", name), "long_gross": a.get("long_gross", 1.0),
                                 "short_gross": a.get("short_gross", 0.0),
                                 "longs": lw, "shorts": sw, "rows": rows,
                                 "equity": CAPITAL, "ret_pct": 0.0}
            state["allocations"][name] = a.get("label", name)
            continue
        eq = CAPITAL
        rows = []
        prev_date = max([d for d in closes[asy[0]] if d < dates[0]], default=None)
        prev = {s: closes[s].get(prev_date) or closes[s][dates[0]] for s in asy}
        for d in dates:
            r = 0.0
            for s in asy:
                px = closes[s][d]
                rr = px / prev[s] - 1 if prev[s] else 0.0
                prev[s] = px
                if s in wl:
                    r += wl[s] * rr
                else:
                    r -= ws[s] * rr
            eq *= (1 + r)
            rows.append({"date": d, "ret_pct": round(r * 100, 3), "equity": round(eq, 2)})
        anchors_out[name] = {"label": a.get("label", name), "long_gross": a.get("long_gross", 1.0),
                             "short_gross": a.get("short_gross", 0.0),
                             "longs": lw, "shorts": sw, "rows": rows,
                             "equity": rows[-1]["equity"], "ret_pct": round((rows[-1]["equity"] / CAPITAL - 1) * 100, 2)}
        state["allocations"][name] = a.get("label", name)

    # SPY benchmark from the same dates
    spy_rows = []
    d0 = sorted(closes["SPY"])[-1]
    eqs = CAPITAL
    spy_dates = [d for d in sorted(closes["SPY"]) if d >= PAPER_START]
    spy_flat = False
    if not spy_dates:
        spy_dates = [sorted(closes["SPY"])[-1]]
        spy_flat = True
    if spy_dates:
        pd = max([d for d in closes["SPY"] if d < spy_dates[0]], default=None)
        pv = closes["SPY"].get(pd) or closes["SPY"][spy_dates[0]]
        if spy_flat:
            spy_rows.append({"date": spy_dates[0], "equity": round(CAPITAL, 2)})
        else:
            for d in spy_dates:
                px = closes["SPY"][d]
                eqs *= (px / pv) if pv else 1
                pv = px
                spy_rows.append({"date": d, "equity": round(eqs, 2)})
    out = {"start": PAPER_START, "capital": CAPITAL, "updated": today,
           "anchors": anchors_out, "spy": spy_rows,
           "spy_ret_pct": round((spy_rows[-1]["equity"] / CAPITAL - 1) * 100, 2) if spy_rows else None}
    OUT.write_text(json.dumps(out, indent=1))
    print("desk_anchors_paper", {k: (v["equity"], v["ret_pct"]) for k, v in anchors_out.items()},
          "spy", out["spy_ret_pct"])


if __name__ == "__main__":
    main()
