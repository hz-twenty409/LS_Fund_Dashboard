#!/usr/bin/env python3
"""Paper thematic long/short book -- AI / semiconductor infrastructure.

Long equal-risk sleeve (AVGO NVDA TSM META MSI) vs a 40% QQQ short hedge and
vs SMH as the theme benchmark. Marks daily from Yahoo closes and appends one
row per session to ledger.jsonl. No orders, no live capital.

  python3 theme_paper.py            # mark + append today's row
  python3 theme_paper.py --status   # print the summary without fetching
"""
import json
import os
import sys
import datetime as dt

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "memory", "theme_paper")
CFG = os.path.join(DIR, "config.json")
LEDGER = os.path.join(DIR, "ledger.jsonl")


def get_json(url, timeout=25):
    r = requests.get(url, timeout=timeout,
                     headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r.json()


def closes(sym, start):
    u = ("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1d"
         % sym)
    res = (get_json(u).get("chart") or {}).get("result") or []
    if not res:
        return {}
    res = res[0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    out = {}
    for i, t in enumerate(ts):
        c = q["close"][i]
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(t, dt.timezone.utc).date()
        if d >= start:
            out[d] = float(c)
    return out


def load_cfg():
    return json.load(open(CFG))


def marks(cfg):
    start = dt.date.fromisoformat(cfg["start_date"])
    syms = list(cfg["longs"]) + [cfg["hedge"]["ticker"], cfg["bench"]]
    data = {s: closes(s, start) for s in syms}
    days = sorted(set.intersection(*[set(v) for v in data.values()]))
    if not days:
        return [], data
    base = {s: data[s][days[0]] for s in syms}
    rows = []
    for d in days:
        ret = {s: data[s][d] / base[s] - 1.0 for s in syms}
        raw = sum(w * ret[s] for s, w in cfg["longs"].items())
        hedged = raw - cfg["hedge"]["short_notional"] * ret[cfg["hedge"]["ticker"]]
        cap = cfg["capital"]
        rows.append({"date": str(d), "ret_raw": round(raw, 5),
                     "ret_hedged": round(hedged, 5),
                     "eq_raw": round(cap * (1 + raw), 2),
                     "eq_hedged": round(cap * (1 + hedged), 2),
                     "smh": round(ret[cfg["bench"]], 5),
                     "legs": {s: round(ret[s], 5) for s in cfg["longs"]}})
    return rows, data


def load_ledger():
    if not os.path.exists(LEDGER):
        return []
    return [json.loads(x) for x in open(LEDGER) if x.strip()]


def save_row(row):
    os.makedirs(DIR, exist_ok=True)
    rows = load_ledger()
    rows = [r for r in rows if r["date"] != row["date"]] + [row]
    rows.sort(key=lambda r: r["date"])
    with open(LEDGER, "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return len(rows)


def summary():
    rows = load_ledger()
    if not rows:
        return "theme paper: no rows yet"
    last = rows[-1]
    cap = load_cfg()["capital"]
    L = ["THEME PAPER (AI/semi long-short, no real money) " + rows[0]["date"]
         + " -> " + last["date"] + " (" + str(len(rows)) + " sessions)"]
    L.append("  long-only  %+.2f%%  eq $%s" % (last["ret_raw"] * 100,
                                               format(last["eq_raw"], ",.0f")))
    L.append("  hedged-40%% %+.2f%%  eq $%s" % (last["ret_hedged"] * 100,
                                                format(last["eq_hedged"], ",.0f")))
    L.append("  SMH bench  %+.2f%%" % (last["smh"] * 100))
    L.append("  legs: " + " ".join("%s %+.1f%%" % (s, v * 100)
                                    for s, v in sorted(last["legs"].items())))
    return "\n".join(L)


def main():
    if "--status" in sys.argv:
        print(summary())
        return 0
    cfg = load_cfg()
    rows, data = marks(cfg)
    if not rows:
        print("theme paper: no sessions since start_date " + cfg["start_date"])
        return 0
    n = save_row(rows[-1])
    print(summary())
    print("  ledger rows: " + str(n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
