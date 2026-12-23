#!/usr/bin/env python3
"""intraday_quotes.py - fresh intraday quotes for the dashboard market tape (zero LLM).

Primary: Yahoo chart API (1d / 5m, meta.regularMarketPrice + chartPreviousClose).
Fallbacks: Binance 24h ticker for BTC/ETH/SOL, Stooq last-close CSV for US tickers.
Writes memory/market/intraday.json.
"""
import datetime, json, pathlib, urllib.request

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
OUT = WS / "memory/market/intraday.json"
TZ = datetime.timezone(datetime.timedelta(hours=8))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

YQ = {"SPY": "SPY", "QQQ": "QQQ", "SMH": "SMH", "VIX": "%5EVIX", "RSP": "RSP",
      "BTC": "BTC-USD", "ETH": "ETH-USD", "SOL": "SOL-USD", "HYPE": "HYPE32196-USD"}
STOOQ = {"SPY": "spy.us", "QQQ": "qqq.us", "SMH": "smh.us", "RSP": "rsp.us"}
BIN = {"BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT"}


def get(url, accept="application/json"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode()


def yahoo_quote(sym):
    j = json.loads(get("https://query1.finance.yahoo.com/v8/finance/chart/" + sym + "?range=1d&interval=5m"))
    m = j["chart"]["result"][0]["meta"]
    px = m.get("regularMarketPrice")
    prev = m.get("chartPreviousClose") or m.get("previousClose")
    if not px:
        raise ValueError("no price")
    pct = ((px / prev - 1) * 100) if prev else None
    return {"price": px, "prev": prev, "pct": pct, "src": "yahoo"}


def binance_quote(sym):
    j = json.loads(get("https://api.binance.com/api/v3/ticker/24hr?symbol=" + sym))
    px = float(j["lastPrice"])
    return {"price": px, "prev": None, "pct": float(j["priceChangePercent"]), "src": "binance"}


def stooq_quote(sym):
    txt = get("https://stooq.com/q/l/?s=" + sym + "&f=sd2t2ohlcv&h&e=csv", "text/csv")
    lines = [l for l in txt.strip().splitlines() if l.strip()]
    if len(lines) < 2:
        raise ValueError("stooq empty")
    parts = lines[1].split(",")
    px = float(parts[6])
    if px <= 0:
        raise ValueError("stooq zero")
    return {"price": px, "prev": None, "pct": None, "src": "stooq"}


def main():
    quotes, errors = {}, []
    for nm, sym in YQ.items():
        got = None
        for fn, arg in ((yahoo_quote, sym), (binance_quote, BIN.get(nm)), (stooq_quote, STOOQ.get(nm))):
            if not arg:
                continue
            try:
                got = fn(arg)
                break
            except Exception as e:
                errors.append(nm + "/" + fn.__name__ + ": " + str(e)[:70])
        if got:
            quotes[nm] = got
    out = {"ts": datetime.datetime.now(TZ).isoformat(timespec="seconds"), "quotes": quotes,
           "errors": errors[-6:]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out))
    print("intraday_quotes", len(quotes), "of", len(YQ), "ok", ("err " + str(errors[:2])) if errors else "")


if __name__ == "__main__":
    main()
