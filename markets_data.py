#!/usr/bin/env python3
"""Market context data for the strategy dashboard: sectors, themes, seasonality, credit/bonds, breadth.
Cached daily at memory/market/markets_data.json. Never raises into the dashboard."""
import json, urllib.request, datetime, pathlib, time, os

WS = pathlib.Path('/home/hanzhong/.openclaw/workspace')
OUT = WS / 'memory/market/markets_data.json'
TZ = datetime.timezone(datetime.timedelta(hours=8))
TODAY = datetime.datetime.now(TZ).date().isoformat()
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'

SECTORS = [("XLK", "Technology"), ("XLF", "Financials"), ("XLV", "Health care"), ("XLY", "Cons. discretionary"),
           ("XLP", "Cons. staples"), ("XLE", "Energy"), ("XLI", "Industrials"), ("XLB", "Materials"),
           ("XLRE", "Real estate"), ("XLU", "Utilities"), ("XLC", "Comm. services")]
THEMES = [("SMH", "Semiconductors"), ("SOXX", "Semis equal-ish"), ("IGV", "Software"), ("BOTZ", "Robotics/AI"),
          ("ARKK", "ARK Innovation"), ("XBI", "Biotech"), ("TAN", "Solar"), ("ITA", "Aerospace/defence"),
          ("KRE", "Regional banks"), ("IBIT", "Bitcoin ETF"), ("GLD", "Gold"), ("USO", "Oil")]
BONDS = [("TLT", "20y+ Treasuries"), ("IEF", "7-10y Treasuries"), ("SHY", "1-3y Treasuries"),
         ("HYG", "US high yield credit"), ("LQD", "US IG credit"), ("EMB", "EM USD debt")]
MACRO = [("DX-Y.NYB", "Dollar index DXY"), ("GC=F", "Gold futures"), ("CL=F", "WTI crude"), ("^TNX", "US 10y yield"), ("^IRX", "US 3m yield"), ("^VIX", "VIX"), ("RSP", "S&P equal weight"), ("SPY", "S&P 500")]


def fetch_json(url, timeout=12):
    """JSON fetch. 2026-12-25: urllib gets timed out by Yahoo's edge while curl on the
    same box answers 200 — so try curl first (http2 + its own TLS fingerprint), then urllib."""
    import subprocess
    try:
        out = subprocess.run(["curl", "-sS", "--compressed", "-m", str(timeout), "-A", UA,
                              "-H", "Accept: application/json", url],
                             capture_output=True, text=True, timeout=timeout + 5)
        if out.returncode == 0 and out.stdout.strip():
            return json.loads(out.stdout)
    except Exception:
        pass
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def yahoo(sym, rng="1y", interval="1d"):
    """Yahoo chart daily closes. Fast-fail: dead fallbacks were removed 2026-12-25.

    r.jina.ai now answers 401 (needs an API key) and stooq answers a JS challenge
    page (no CSV), so both were burning ~2-3 min per symbol before failing. Now:
    2 Yahoo attempts at 12 s, then the stooq CSV only if it really looks like CSV
    (checked by the header row).
    """
    url = "https://query2.finance.yahoo.com/v8/finance/chart/" + sym + "?range=" + rng + "&interval=" + interval
    last = None
    for attempt in range(2):
        try:
            j = fetch_json(url, timeout=12)
            return _rows(j)
        except Exception as e:
            last = e
            time.sleep(1.0)
    try:
        if sym.isalpha():
            req = urllib.request.Request("https://stooq.com/q/d/l/?s=" + sym.lower() + ".us&i=d",
                                         headers={"User-Agent": UA})
            txt = urllib.request.urlopen(req, timeout=12).read().decode("utf-8", "ignore")
            if txt.lstrip().lower().startswith("date,"):
                rows = []
                for line in txt.strip().splitlines()[1:]:
                    parts = line.split(",")
                    if len(parts) >= 5 and parts[4] not in ("", "N/A"):
                        try:
                            rows.append([parts[0], float(parts[4])])
                        except Exception:
                            pass
                if len(rows) > 20:
                    return rows[-260:]
            else:
                last = last or ValueError("stooq returned an HTML challenge page, not CSV")
    except Exception as e:
        last = e
    raise last


def _rows(j):
    r = j["chart"]["result"][0]
    ts = r["timestamp"]
    q = r["indicators"]["quote"][0]
    cl = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
    return [[datetime.datetime.fromtimestamp(t, tz=TZ).date().isoformat(), c] for t, c in zip(ts, cl) if c is not None]


def main():
    try:
        cache = json.loads(OUT.read_text())
    except Exception:
        cache = {}
    if cache.get("fetched") == TODAY and cache.get("sectors"):
        return cache
    out = dict(cache)
    out["fetched"] = TODAY
    prev = {k: cache.get(k) for k in ("sectors", "themes", "bonds", "macro", "crypto", "spy_monthly", "treasury")}
    out["sectors"], out["themes"], out["bonds"], out["macro"] = {}, {}, {}, {}
    try:
        # Pacing: Yahoo throttles bursts (timeouts, not just 429) — space the calls.
        # MD_PACE env overrides (seconds); default 1.5 s between symbols.
        pace = float(os.environ.get("MD_PACE", "1.5"))
        for sym, _ in SECTORS:
            try:
                out["sectors"][sym] = yahoo(sym)
            except Exception as e:
                print("WARN sector", sym, e)
            time.sleep(pace)
        for sym, _ in THEMES:
            try:
                out["themes"][sym] = yahoo(sym)
            except Exception as e:
                print("WARN theme", sym, e)
            time.sleep(pace)
        for sym, _ in BONDS:
            try:
                out["bonds"][sym] = yahoo(sym)
            except Exception as e:
                print("WARN bond", sym, e)
            time.sleep(pace)
        for sym, _ in MACRO:
            try:
                out["macro"][sym] = yahoo(sym)
            except Exception as e:
                print("WARN macro", sym, e)
            time.sleep(pace)
        try:
            req = urllib.request.Request("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/" + TODAY[:4] + "/all?type=daily_treasury_yield_curve&field_tdr_date_value=" + TODAY[:4] + "&page&_format=csv", headers={"User-Agent": UA})
            csv_txt = urllib.request.urlopen(req, timeout=25).read().decode()
            lines = [l for l in csv_txt.strip().splitlines() if l.strip()]
            hdr = [h.strip('"') for h in lines[0].split(",")]
            rows = [l.split(",") for l in lines[1:]]
            rows.sort(key=lambda r: datetime.datetime.strptime(r[0], "%m/%d/%Y"))
            latest = rows[-1]
            out["treasury"] = {"asof": datetime.datetime.strptime(latest[0], "%m/%d/%Y").date().isoformat(),
                               "curve": {hdr[i]: float(latest[i]) for i in range(1, len(hdr)) if latest[i] not in ("", "N/A")}}
        except Exception as e:
            print("WARN treasury", e)
        try:
            out["spy_monthly"] = yahoo("SPY", "25y", "1mo")
        except Exception as e:
            print("WARN spy_monthly", e)
        for sym, cid in (("eth", "ethereum"), ("hype", "hyperliquid")):
            try:
                j = fetch_json("https://api.coingecko.com/api/v3/coins/" + cid + "/market_chart?vs_currency=usd&days=365&interval=daily")
                out.setdefault("crypto", {})[sym] = [[datetime.datetime.fromtimestamp(p[0] / 1000, tz=TZ).date().isoformat(), p[1]] for p in j["prices"]]
            except Exception as e:
                print("WARN crypto", sym, e)
        for k, v in prev.items():
            if v and not out.get(k):
                out[k] = v
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(out))
        print("markets_data refreshed", TODAY, "sectors", len(out["sectors"]), "themes", len(out["themes"]),
              "bonds", len(out["bonds"]), "macro", len(out["macro"]), "spy_monthly", len(out.get("spy_monthly") or []),
              "crypto", list((out.get("crypto") or {}).keys()))
    except Exception as e:
        print("WARN markets_data failed, using cache:", e)
    return out


if __name__ == "__main__":
    main()
