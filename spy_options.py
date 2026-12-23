#!/usr/bin/env python3
"""spy_options.py - SPY option-chain feed for the dashboard.

Source: maximum-pain.com public API (Schwab-sourced chain):
  https://z2xrl3wuz3wox3ufkdnyzcocai0eglhd.lambda-url.us-east-1.on.aws/api/options/straddle/SPY
Returns every listed expiry with per-strike call/put OI, volume, IV, delta, gamma.
Derived here: max-pain pin per expiry, expected move (ATM straddle), call/put walls,
top OI/volume strikes, put/call ratios and a net-gamma exposure proxy.
"""
import datetime, json, pathlib, re, urllib.request

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
CACHE = WS / "memory/market/spy_options.json"
API = "https://z2xrl3wuz3wox3ufkdnyzcocai0eglhd.lambda-url.us-east-1.on.aws/api/options/straddle/SPY"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
TZ = datetime.timezone(datetime.timedelta(hours=8))


def _num(x, default=0.0):
    try:
        v = float(x)
        return v if v == v else default
    except Exception:
        return default


def _parse_ot(ot):
    m = re.match(r"^[A-Z]+(\d{6})([CP])(\d{8})$", ot or "")
    if not m:
        return None
    ymd, cp, strike = m.groups()
    try:
        d = datetime.datetime.strptime(ymd, "%y%m%d").date()
    except ValueError:
        return None
    return d, cp, int(strike) / 1000.0


def fetch_raw():
    req = urllib.request.Request(API, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode())


def compute(raw, today=None):
    today = today or datetime.datetime.now(TZ).date()
    spot = _num(raw.get("stockPrice"))
    rows = raw.get("straddles") or []
    by_exp = {}
    for row in rows:
        p = _parse_ot(row.get("ot"))
        if not p:
            continue
        d, cp, k = p
        e = by_exp.setdefault(d, {})
        st = e.setdefault(k, {"call_oi": 0.0, "put_oi": 0.0, "call_vol": 0.0, "put_vol": 0.0,
                              "civ": 0.0, "piv": 0.0, "cde": 0.0, "pde": 0.0,
                              "cga": 0.0, "pga": 0.0, "c_mid": 0.0, "p_mid": 0.0})
        # every row carries both legs; call leg fields = coi/cv..., put leg = poi/pv...
        st["call_oi"] += _num(row.get("coi"))
        st["put_oi"] += _num(row.get("poi"))
        st["call_vol"] += _num(row.get("cv"))
        st["put_vol"] += _num(row.get("pv"))
        st["civ"] = max(st["civ"], _num(row.get("civ")))
        st["piv"] = max(st["piv"], _num(row.get("piv")))
        st["cde"] = _num(row.get("cde"))
        st["pde"] = _num(row.get("pde"))
        st["cga"] = _num(row.get("cga"))
        st["pga"] = _num(row.get("pga"))
        ca, cb = _num(row.get("ca")), _num(row.get("cb"))
        pa, pb = _num(row.get("pa")), _num(row.get("pb"))
        if ca > 0 and cb > 0:
            st["c_mid"] = (ca + cb) / 2.0
        if pa > 0 and pb > 0:
            st["p_mid"] = (pa + pb) / 2.0

    expiries = []
    for d, chain in sorted(by_exp.items()):
        ks = sorted(chain)
        if not ks:
            continue
        call_oi = sum(s["call_oi"] for s in chain.values())
        put_oi = sum(s["put_oi"] for s in chain.values())
        call_vol = sum(s["call_vol"] for s in chain.values())
        put_vol = sum(s["put_vol"] for s in chain.values())
        # max pain: strike that minimises total option value paid to holders
        best_k, best_cost = None, None
        for k in ks:
            cost = 0.0
            for s, row in chain.items():
                if s < k:
                    cost += row["call_oi"] * (k - s)
                elif s > k:
                    cost += row["put_oi"] * (s - k)
            if best_cost is None or cost < best_cost:
                best_k, best_cost = k, cost
        atm = min(ks, key=lambda k: abs(k - spot)) if spot else ks[len(ks) // 2]
        st_atm = chain[atm]
        exp_move = (st_atm["c_mid"] + st_atm["p_mid"]) or 0.0
        call_wall = max(ks, key=lambda k: chain[k]["call_oi"]) if call_oi else None
        put_wall = max(ks, key=lambda k: chain[k]["put_oi"]) if put_oi else None
        # net gamma exposure proxy: $ per 1% move, calls +, puts -
        gex = sum((r["cga"] * r["call_oi"] - r["pga"] * r["put_oi"]) for r in chain.values()) * 100.0 * spot * spot * 0.01 if spot else 0.0
        expiries.append({
            "expiry": d.isoformat(), "dte": (d - today).days,
            "call_oi": int(call_oi), "put_oi": int(put_oi),
            "call_vol": int(call_vol), "put_vol": int(put_vol),
            "pcr_oi": round(put_oi / call_oi, 2) if call_oi else None,
            "pcr_vol": round(put_vol / call_vol, 2) if call_vol else None,
            "max_pain": best_k,
            "max_pain_dist_pct": round((best_k / spot - 1) * 100, 2) if (best_k and spot) else None,
            "expected_move": round(exp_move, 2),
            "expected_move_pct": round(exp_move / spot * 100, 2) if spot else None,
            "atm_strike": atm, "call_wall": call_wall, "put_wall": put_wall,
            "net_gex_1pct": round(gex, 0),
            "skew_iv_pp": round(st_atm["piv"] - st_atm["civ"], 1),
            "_chain": chain,
        })

    if not expiries:
        return {"ok": False, "error": "no expiries parsed", "fetched": datetime.datetime.now(TZ).isoformat(timespec="seconds"), "source": "maximum-pain.com API"}

    # focus = nearest expiry (today's if listed, else next) with real OI
    future = [e for e in expiries if e["dte"] >= 0 and (e["call_oi"] + e["put_oi"]) > 0]
    focus = (future or expiries)[0]
    chain = focus.pop("_chain")
    ks = sorted(chain)
    focus.update({
        "strikes_n": len(ks),
        "top_call_oi": sorted(((k, chain[k]["call_oi"]) for k in ks), key=lambda x: -x[1])[:5],
        "top_put_oi": sorted(((k, chain[k]["put_oi"]) for k in ks), key=lambda x: -x[1])[:5],
        "top_call_vol": sorted(((k, chain[k]["call_vol"]) for k in ks), key=lambda x: -x[1])[:5],
        "top_put_vol": sorted(((k, chain[k]["put_vol"]) for k in ks), key=lambda x: -x[1])[:5],
        "top_volume": sorted(((k, chain[k]["call_vol"] + chain[k]["put_vol"]) for k in ks), key=lambda x: -x[1])[:5],
    })
    # raw chain near spot for rendering (sorted)
    focus["chain"] = [{
        "strike": k,
        "call_oi": int(chain[k]["call_oi"]), "put_oi": int(chain[k]["put_oi"]),
        "call_vol": int(chain[k]["call_vol"]), "put_vol": int(chain[k]["put_vol"]),
        "civ": round(chain[k]["civ"], 1), "piv": round(chain[k]["piv"], 1),
        "cde": round(chain[k]["cde"], 3), "pde": round(chain[k]["pde"], 3),
        "gex": round((chain[k]["cga"] * chain[k]["call_oi"] - chain[k]["pga"] * chain[k]["put_oi"]) * 100.0 * spot * spot * 0.01, 0) if spot else 0,
    } for k in ks]
    for e in expiries:
        e.pop("_chain", None)

    return {
        "ok": True,
        "fetched": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
        "source": "maximum-pain.com option chain (Schwab data)",
        "spot": spot,
        "chain_as_of": raw.get("createdOn"),
        "expiry_count": len(expiries),
        "focus_expiry": focus["expiry"],
        "focus": focus,
        "expiries": expiries,
    }


def refresh(save=True):
    try:
        raw = fetch_raw()
        out = compute(raw)
    except Exception as e:
        out = {"ok": False, "error": str(e)[:200], "fetched": datetime.datetime.now(TZ).isoformat(timespec="seconds"), "source": "maximum-pain.com option chain (Schwab data)"}
    if save:
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps(out))
        except Exception as e:
            print("WARN save spy_options", e)
    return out


def load():
    try:
        return json.loads(CACHE.read_text())
    except Exception:
        return {}


if __name__ == "__main__":
    d = refresh()
    print("spy_options ok", d.get("ok"), "spot", d.get("spot"), "focus", d.get("focus_expiry"),
          "expiries", d.get("expiry_count"), "maxpain", (d.get("focus") or {}).get("max_pain"),
          "err", d.get("error"))
