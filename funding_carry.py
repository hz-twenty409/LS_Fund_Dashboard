#!/usr/bin/env python3
"""funding_carry.py - spot/perp funding carry screener (Hyperliquid perps).

For each candidate: current hourly funding (annualised), 21-day average funding
(annualised), perp premium over oracle (basis), open interest and 24h volume.
Writes memory/crypto/funding_carry.json. Read-only, no orders.
"""
import json
import pathlib
import time
import urllib.request

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
OUT = WS / "memory" / "crypto" / "funding_carry.json"
API = "https://api.hyperliquid.xyz/info"
CANDIDATES = ["HYPE", "BTC", "ETH", "SOL", "XRP", "DOGE", "SUI", "JUP", "MET"]
FLOOR_APR = 8.0
UA = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}


def post(payload, timeout=25):
    req = urllib.request.Request(API, data=json.dumps(payload).encode(), headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def main():
    d = post({"type": "metaAndAssetCtxs"})
    names = [u["name"] for u in d[0]["universe"]]
    ctx = d[1]
    now_ms = int(time.time() * 1000)
    rows = []
    for sym in CANDIDATES:
        if sym not in names:
            continue
        c = ctx[names.index(sym)]
        f1h = float(c.get("funding") or 0.0)
        mark = float(c.get("markPx") or 0.0)
        oi = float(c.get("openInterest") or 0.0) * mark
        vol = float(c.get("dayNtlVlm") or 0.0)
        apr = f1h * 24 * 365 * 100
        apr21 = None
        try:
            hist = post({"type": "fundingHistory", "coin": sym, "startTime": now_ms - 21 * 86400 * 1000})
            rates = [float(x["fundingRate"]) for x in hist] if hist else []
            if rates:
                apr21 = sum(rates) / len(rates) * 24 * 365 * 100
        except Exception:
            pass
        rows.append({
            "sym": sym,
            "funding_1h": f1h,
            "apr": apr,
            "apr_21d": apr21,
            "premium": float(c.get("premium") or 0.0),
            "mark": mark,
            "oi_usd": oi,
            "vol24h_usd": vol,
            "qualifies": apr >= FLOOR_APR and (apr21 is None or apr21 >= FLOOR_APR),
        })
    rows.sort(key=lambda r: -(r["apr_21d"] if r["apr_21d"] is not None else r["apr"]))
    out = {"as_of": time.strftime("%Y-%m-%d %H:%M", time.localtime(now_ms / 1000)),
           "source": "Hyperliquid perps", "floor_apr": FLOOR_APR, "rows": rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    print("funding_carry:", ", ".join("%s %.1f%%" % (r["sym"], r["apr"]) for r in rows[:4]))


if __name__ == "__main__":
    main()
