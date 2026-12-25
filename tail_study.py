#!/usr/bin/env python3
"""tail_study.py — heavy right tails: what concentration actually costs (zero-LLM).

Source: the comment Hz sent 2026-12-25 (Bessembinder 2018: ~4% of US listings made all
net wealth creation above T-bills) plus the "Fishing Spots and Crowding Review".

Two measurable halves, both on our own cached 5y daily prices:
  temporal      which days pay for a 5-year holding period (SPY): share of net log
                return in the top 1% of days, and CAGR if the best N days were missed.
  cross-section random equal-weight N-stock baskets from the 59-name universe:
                median CAGR, quartiles, share beating SPY. CAVEAT: current listings
                only, so the universe is survivorship-inflated and UNDERSTATES the
                effect the literature reports. Printed on the card, do not cite.

Writes memory/neutral/tail.json. Never raises into the dashboard.
"""
import datetime, json, math, pathlib, random, statistics as st

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
PRICES = WS / "memory/neutral/prices.json"
OUT = WS / "memory/neutral/tail.json"
N_DRAWS = 4000
SEED = 7
SIZES = [1, 2, 3, 5, 10, 20]


def load(p, default=None):
    try:
        return json.loads(pathlib.Path(p).read_text())
    except Exception:
        return default


def cagr(total, yrs):
    if yrs <= 0 or total <= -1:
        return None
    return ((1 + total) ** (1 / yrs) - 1) * 100


def temporal(spy_rows):
    rows = sorted(spy_rows)
    vals = [rows[i][1] / rows[i - 1][1] - 1 for i in range(1, len(rows))]
    yrs = len(vals) / 252.0
    total = math.prod(1 + v for v in vals) - 1
    logtot = sum(math.log(1 + v) for v in vals)
    order = sorted(range(len(vals)), key=lambda i: -vals[i])
    top1 = max(1, int(round(len(vals) * 0.01)))
    top1_share = sum(vals[i] for i in order[:top1]) / logtot * 100 if logtot else None
    acc, half_days = 0.0, None
    for j, i in enumerate(order):
        acc += math.log(1 + vals[i])
        if acc >= logtot / 2:
            half_days = j + 1
            break
    miss = []
    for k in (0, 5, 10, 20, 30):
        drop = set(order[:k])
        t = math.prod(1 + (0 if i in drop else v) for i, v in enumerate(vals)) - 1
        miss.append({"miss": k, "total_pct": round(t * 100, 2), "cagr_pct": round(cagr(t, yrs) or 0, 2)})
    return {
        "start": rows[0][0], "end": rows[-1][0], "days": len(vals),
        "total_pct": round(total * 100, 2), "cagr_pct": round(cagr(total, yrs) or 0, 2),
        "top1pct_days": top1, "top1pct_share_of_net_pct": round(top1_share, 1) if top1_share else None,
        "half_net_days": half_days, "half_net_pct_of_days": round(half_days / len(vals) * 100, 2) if half_days else None,
        "miss_best": miss,
    }


def cross_section(px, spy_cagr):
    syms = [s for s in px if isinstance(px[s], dict) and px[s].get("rows")]
    maps = {s: dict((d, v) for d, v in px[s]["rows"]) for s in syms}
    common = sorted(set.intersection(*[set(m) for m in maps.values()]))
    if len(common) < 250:
        return None
    yrs = len(common) / 252.0
    tot = {s: maps[s][common[-1]] / maps[s][common[0]] - 1 for s in syms}
    seed_tt = random.Random(SEED)
    rows, hist = [], None
    for n in SIZES:
        vals = []
        for _ in range(N_DRAWS):
            pick = seed_tt.sample(syms, n)
            tr = sum(tot[s] for s in pick) / n
            vals.append(cagr(tr, yrs) or 0)
        vals.sort()
        beat = sum(1 for v in vals if v > spy_cagr) / len(vals) * 100
        rows.append({"n": n, "median_pct": round(vals[len(vals) // 2], 2),
                     "p25_pct": round(vals[len(vals) // 4], 2), "p75_pct": round(vals[3 * len(vals) // 4], 2),
                     "p10_pct": round(vals[len(vals) // 10], 2), "p90_pct": round(vals[9 * len(vals) // 10], 2),
                     "beat_spy_pct": round(beat, 0)})
        if n == 5:
            lo, hi = min(vals), max(vals)
            step = (hi - lo) / 18 or 1
            hist = [{"lo": round(lo + i * step, 1), "hi": round(lo + (i + 1) * step, 1),
                     "n": sum(1 for v in vals if lo + i * step <= v < lo + (i + 1) * step)} for i in range(18)]
    return {
        "universe": len(syms), "start": common[0], "end": common[-1], "years": round(yrs, 2),
        "draws": N_DRAWS, "sizes": SIZES, "spy_cagr_pct": round(spy_cagr, 2),
        "caveat": ("Universe = current listings with cached prices only. Survivorship-inflated: "
                   "delisted losers are absent, so the median basket looks far better than the "
                   "literature reports (Bessembinder 2018). Do not cite these numbers as evidence."),
        "rows": rows, "hist_n5": hist,
    }


def main():
    px = load(PRICES, {}) or {}
    spy = (px.get("SPY") or {}).get("rows") or []
    if not spy:
        print("WARN no SPY rows")
        return {}
    tp = temporal(spy)
    cs = cross_section(px, tp["cagr_pct"])
    out = {"generated": datetime.date.today().isoformat(), "temporal": tp, "cross_section": cs,
           "refs": {"cross_section_claim": "Bessembinder (2018), Do Stocks Outperform Treasury Bills?"}}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    print("tail_study: SPY", tp["cagr_pct"], "% cagr | half net from", tp["half_net_days"], "days |",
          "basket universe", (cs or {}).get("universe"), "N=5 median", ((cs or {}).get("rows") or [{}])[3].get("median_pct"))
    return out


if __name__ == "__main__":
    main()
