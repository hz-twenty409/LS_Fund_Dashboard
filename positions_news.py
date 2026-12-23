#!/usr/bin/env python3
"""positions_news.py - general market-regime headlines (Hz 2026-12-21).

Replaces the per-position ticker feed with 5-10 broad regime headlines:
equities, Fed/rates, inflation, commodities, volatility and crypto.
Sources: Google News RSS queries (US edition), 3-day window, deduped.
Output: memory/news/positions_news.json  (items carry a category tag)
"""
import json, pathlib, urllib.request, urllib.parse, re, html, datetime

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
DIR = WS / "memory/news"
OUT = DIR / "positions_news.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
TZ = datetime.timezone(datetime.timedelta(hours=8))
NOW = datetime.datetime.now(TZ)

# (category, query, max items)
QUERIES = [
    ("Equities", "stock market today S&P 500", 2),
    ("Rates", "Federal Reserve interest rates", 2),
    ("Inflation", "inflation CPI data", 1),
    ("Volatility", "VIX stock market volatility", 1),
    ("Commodities", "oil prices commodities", 1),
    ("Crypto", "bitcoin crypto market", 2),
    ("Crypto", "ethereum solana crypto news", 2),
    ("Crypto", "crypto ETF regulation", 1),
]
MAX_ITEMS = 10
WINDOW_DAYS = 3


def get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")


TAG = re.compile("<.*?>")


def parse_items(xml_text):
    items = []
    for m in re.finditer("<item>(.*?)</item>", xml_text, re.S):
        b = m.group(1)
        t = re.search("<title>(.*?)</title>", b, re.S)
        l = re.search("<link>(.*?)</link>", b, re.S)
        p = re.search("<pubDate>(.*?)</pubDate>", b, re.S)
        if not (t and l):
            continue
        title = html.unescape(TAG.sub("", t.group(1))).strip()
        link = html.unescape(l.group(1).strip())
        pub = p.group(1).strip() if p else ""
        if not title or not link:
            continue
        items.append({"title": title, "link": link, "published": pub})
    return items


def parse_date(s):
    for f in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            d = datetime.datetime.strptime(s, f)
            return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            pass
    return None


def source_of(link):
    try:
        return link.split("/")[2].replace("www.", "")
    except Exception:
        return ""


def main():
    cutoff = NOW - datetime.timedelta(days=WINDOW_DAYS)
    seen = set()
    out = []
    for cat, q, cap in QUERIES:
        qq = urllib.parse.quote(q)
        urls = ["https://news.google.com/rss/search?q=" + qq + "&hl=en-US&gl=US&ceid=US:en",
                "https://www.bing.com/news/search?q=" + qq + "&format=rss&mkt=en-US"]
        x = None
        for u in urls:
            try:
                x = get(u)
                break
            except Exception as e:
                print("WARN", cat, str(e)[:60])
        if not x:
            continue
        got = 0
        for it in parse_items(x):
            d = parse_date(it["published"])
            if d and d < cutoff:
                continue
            key = re.sub(r"[^a-z0-9 ]", "", it["title"].lower())[:70]
            if key in seen:
                continue
            seen.add(key)
            out.append({"category": cat, "ticker": cat, "title": it["title"], "link": it["link"],
                        "source": source_of(it["link"]),
                        "published": d.astimezone(TZ).strftime("%Y-%m-%d %H:%M") if d else "",
                        "_epoch": int(d.timestamp()) if d else 0})
            got += 1
            if got >= cap:
                break
    out.sort(key=lambda x: -x["_epoch"])
    out = out[:MAX_ITEMS]
    for it in out:
        it.pop("_epoch", None)
    DIR.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"fetched": NOW.strftime("%Y-%m-%d %H:%M SGT"),
                               "kind": "regime", "items": out}, indent=1))
    print("news items", len(out), "categories", len(set(i["category"] for i in out)))


if __name__ == "__main__":
    main()
