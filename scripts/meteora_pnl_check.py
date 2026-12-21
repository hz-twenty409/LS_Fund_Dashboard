#!/usr/bin/env python3
"""Meteora DLMM PnL check + ENTRY GATES.

Two jobs, both evidence-only (read-only, no keys):
  1. pull live pool detail for the strategy's token set (fees / TVL / bin step);
  2. validate every recorded position in pnl_state.json and FAIL the run when a
     position breaks a sizing or record rule.

Gates (exit 3 on any failure — a warning is not a gate):
  G1 state      every position has pool, address, entry_price, range_min,
                range_max, bin_step, size_usd, entered_at, move_p90_pct,
                stop_price. Missing key => unmeasurable, refuse.
  G2 width      half_width_pct >= move_p80_pct (28-week p80 of weekly |move|,
                i.e. the 80% coverage point). move_p90_pct is reported as
                headroom, not gated — one number decides, and it is the
                documented >=80%-coverage rule.
                A range narrower than the measured move is a leveraged
                directional bet, not market making (-6.83% week: full range
                -0.058% vs +/-4% -2.49% = 42.7x IL amplification).
  G3 stop       stop_price must sit ABOVE range_min and at/below entry_price,
                with >=2% headroom above the floor (stop >= floor*1.02).
                A bin_step*bins edge is not a stop, stop == range_min means
                the position is already fully converted, and a stop 0.4% above
                the floor fires at ~99% conversion (2026-12-20: 50.805 floor
                vs 51.00 shelf stop) - a decorative stop is not a stop.
  G4 capacity   bins = ln(range_max/range_min)/ln(1+bin_step/10000); >70 bins
                requires position_type == "dynamic" (default range maxes at 70,
                dynamic at 1,400 — a +/-12% step-4 core is ~565 bins).
  G5 identity   positions entered on/after 2026-11-16 must record token_mint
                and total_supply_at_entry. A redenomination (STONK ~71:1)
                re-bases every unit price, so without the mint + supply the
                PnL is unmeasurable forever — 2nd trial lost that way. Rows
                before the enforcement date are reported as a NOTE, not failed,
                so the gate cannot fire falsely on a pre-existing position.

Usage:
  meteora_pnl_check.py                 pools + gates
  meteora_pnl_check.py --pools-only    skip the state gates
  meteora_pnl_check.py --stops         evaluate stop touches (intraday low, not the close)
  meteora_pnl_check.py --state PATH    override state file
Env: METEORA_PNL_STATE  (default: the first existing of ~/fleet/strategies/meteora-dlmm/pnl_state.json,
      ~/.openclaw/workspace/strategies/meteora-dlmm/pnl_state.json)
Exit: 0 all gates pass · 1 fatal (network/parse) · 3 gate failure
"""
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
API = "https://dlmm.datapi.meteora.ag/pools"
OHLC_BINANCE = "https://api.binance.com/api/v3/klines"
STOP_SYMBOL_DEFAULT = "SOLUSDC"  # override per position with "stop_symbol"
STOP_HEADROOM = 1.02
RENT_SOL = 0.059          # position account rent, refundable on close
TX_COST_SOL_EST = 0.005  # open/close/claim tx fees, rough
MIN_ACTIVE_SHARE_PCT = 0.01  # G3: stop must sit >=2% above the range floor
_STATE_CANDIDATES = [
    os.path.expanduser("~/fleet/strategies/meteora-dlmm/pnl_state.json"),
    os.path.expanduser("~/.openclaw/workspace/strategies/meteora-dlmm/pnl_state.json"),
]


def _default_state():
    """Prefer an existing state file. A missing default reads as "no positions"
    and looks like a clean run -- the exact silent-guard failure of 2026-11-15."""
    for cand in _STATE_CANDIDATES:
        if os.path.exists(cand):
            return cand
    return _STATE_CANDIDATES[0]


STATE = os.environ.get("METEORA_PNL_STATE") or _default_state()

REQUIRED = [
    "pool", "address", "entry_price", "range_min", "range_max",
    "bin_step", "size_usd", "entered_at", "move_p80_pct", "stop_price",
]

# G5: identity of the token, so a redenomination cannot erase the PnL.
IDENTITY_KEYS = ["token_mint", "total_supply_at_entry"]
IDENTITY_ENFORCED_FROM = "2026-11-16"


def fetch(sort, filter_by, page_size=200):
    parts = [f"sort_by={sort}", f"page_size={page_size}"]
    parts.append("filter_by=" + urllib.parse.quote(filter_by))
    url = API + "?" + "&".join(parts)
    req = urllib.request.Request(url, headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=30))["data"]


def pools_report():
    rows = fetch("fee_tvl_ratio_24h:desc", "tvl>=1000000 && is_blacklisted=false")
    best = {}
    for p in rows:
        name = (p.get("name") or "").lower()
        cfg = p.get("pool_config", {})
        rec = {
            "name": p.get("name") or "",
            "address": p.get("address"),
            "tvl": p.get("tvl", 0),
            "vol24h": p.get("volume", {}).get("24h", 0),
            "fees24h": p.get("fees", {}).get("24h", 0),
            "fee_tvl_24h": p.get("fee_tvl_ratio", {}).get("24h", 0),
            "bin_step": cfg.get("bin_step", 0),
            "base_fee_pct": cfg.get("base_fee_pct", 0),
        }
        if name not in best or rec["tvl"] > best[name]["tvl"]:
            best[name] = rec

    lookup = {}
    for k, rec in best.items():
        if k.startswith("sol-usdc"):
            lookup["sol-usdc"] = rec
        if k.startswith("hype-sol"):
            lookup["hype-sol"] = rec
        if "met-sol" in k:
            lookup.setdefault("met-sol", rec)
        if "jup-sol" in k:
            lookup.setdefault("jup-sol", rec)

    for name in ["sol-usdc", "hype-sol", "met-sol", "jup-sol"]:
        rec = lookup.get(name)
        if not rec:
            print(f"\n-- {name}: NOT IN CANDIDATE SET (tvl>=1M) --")
            continue
        print(f"\n-- {rec['name']} ({rec['address'][:8]}) --")
        print(f"  TVL ${rec['tvl']:,.0f} | VOL24h ${rec['vol24h']:,.0f} | FEES24h ${rec['fees24h']:,.0f}"
              f" | fees/TVL {rec['fee_tvl_24h']:.4f}%/d | bin_step {rec['bin_step']} | base {rec['base_fee_pct']}%")
        fr = rec["fee_tvl_24h"] / 100.0  # fraction/day
        for mv in (1.5, 2.0, 3.0):
            il = 2 * (mv ** 0.5) / (1 + mv) - 1  # negative
            days = (-il) / fr if fr else 0
            print(f"    IL @ {mv:.1f}x move: {il * 100:.1f}%  (days of fees/TVL to recover: {days:,.0f}d)")


def load_positions(path):
    if not os.path.exists(path):
        return None, f"state file missing: {path} (no position exists without a row)"
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return None, f"state file unreadable: {e}"
    if isinstance(data, dict):
        pos = data.get("positions") or []
    elif isinstance(data, list):
        pos = data
    else:
        return None, "state file is not an object or list"
    if not isinstance(pos, list) or not pos:
        return None, "state file holds no positions"
    return pos, None


def bins_for(lo, hi, bin_step):
    if lo <= 0 or hi <= lo or bin_step <= 0:
        return 0
    return math.log(hi / lo) / math.log(1 + bin_step / 10000.0)


def check_position(p, i):
    fails = []
    missing = [k for k in REQUIRED if p.get(k) in (None, "", 0)]
    if missing:
        fails.append(f"G1 state: missing/zero {', '.join(missing)} -> PnL unmeasurable")
        return fails, {}

    entry = float(p["entry_price"])
    lo, hi = float(p["range_min"]), float(p["range_max"])
    step = float(p["bin_step"])
    stop = float(p["stop_price"])
    p80 = float(p["move_p80_pct"])
    p90 = float(p.get("move_p90_pct") or 0)

    if not (lo < entry < hi):
        fails.append("G1 state: entry_price not inside [range_min, range_max]")

    half = min(entry - lo, hi - entry) / entry * 100.0
    if half + 1e-9 < p80:
        fails.append(f"G2 width: half-width {half:.2f}% < p80 move {p80:.2f}% "
                     f"(narrower than the 80%-coverage point = leveraged directional bet)")

    if abs(stop - lo) < 1e-12:
        fails.append(f"G3 stop: stop_price == range_min ({lo:g}) -> fires after full conversion")
    elif not (lo < stop <= entry):
        fails.append(f"G3 stop: stop_price {stop:g} must be > range_min {lo:g} and <= entry {entry:g}")
    elif stop + 1e-9 < lo * STOP_HEADROOM:
        fails.append(f"G3 stop: stop_price {stop:g} is only {(stop / lo - 1) * 100:.2f}% above floor {lo:g} "
                     f"-> needs >={(STOP_HEADROOM - 1) * 100:.0f}% headroom (stop >= {lo * STOP_HEADROOM:.3f}); "
                     f"a near-floor stop fires at ~100% conversion")

    # G5 identity — enforced for new rows only; older rows get a NOTE.
    entered = str(p.get("entered_at") or "")[:10]
    pre_g5 = entered < IDENTITY_ENFORCED_FROM
    if not pre_g5:
        missing_id = [k for k in IDENTITY_KEYS if p.get(k) in (None, "", 0)]
        if missing_id:
            fails.append(f"G5 identity: missing {', '.join(missing_id)} -> a token "
                         f"redenomination makes PnL unmeasurable (STONK ~71:1)")

    n_bins = bins_for(lo, hi, step)
    if n_bins > 70 and str(p.get("position_type", "")).lower() != "dynamic":
        fails.append(f"G4 capacity: {n_bins:,.0f} bins > default 70 -> position_type must be 'dynamic'")

    info = (f"half {half:.2f}% vs p80 {p80:.2f}%"
            + (f" (p90 {p90:.2f}%: {'covered' if half >= p90 else 'tail open'})" if p90 else "")
            + f" | stop {stop:g} (>floor {lo:g}) | {n_bins:,.0f} bins step {step:g}")
    info += f" | costs: rent {RENT_SOL} SOL (refundable) + ~{TX_COST_SOL_EST} SOL tx"
    share = p.get("active_share_pct")
    if share is None:
        info += " | active_share_pct: missing (estimate before entry)"
    else:
        try:
            share = float(share)
            info += f" | active share {share:.3f}%"
            if share < MIN_ACTIVE_SHARE_PCT:
                fails.append(f"G7 active share: {share:.3f}% < {MIN_ACTIVE_SHARE_PCT}% -> fees will not cover costs")
        except Exception:
            info += " | active_share_pct: unparseable"
    if pre_g5:
        info += " | pre-G5 row: no token_mint/total_supply_at_entry (gate starts " + IDENTITY_ENFORCED_FROM + ")"
    return fails, info


def gates_report():
    pos, err = load_positions(STATE)
    print("\n" + "=" * 70)
    print("ENTRY GATES  (state:", STATE + ")")
    print("=" * 70)
    if err:
        print("FAIL " + err)
        print("VERDICT: FAIL (exit 3)")
        return 3
    total_fail = 0
    for i, p in enumerate(pos, 1):
        fails, info = check_position(p, i)
        label = p.get("pool") or f"#{i}"
        print(f"\n[{i}] {label}")
        if info:
            print("     " + info)
        for f in fails:
            print("  FAIL " + f)
        if not fails:
            print("  PASS all gates")
        total_fail += len(fails)
    print("\nVERDICT:", "PASS" if total_fail == 0 else f"FAIL ({total_fail} gate failure(s))")
    return 0 if total_fail == 0 else 3


def _klines(symbol, start_ms, end_ms, interval="1h"):
    """Page hourly candles from Binance. Raises on any non-200 / parse failure."""
    out, cur = [], start_ms
    while cur < end_ms:
        url = (f"{OHLC_BINANCE}?symbol={symbol}&interval={interval}"
               f"&startTime={cur}&endTime={end_ms}&limit=1000")
        req = urllib.request.Request(url, headers=UA)
        batch = json.load(urllib.request.urlopen(req, timeout=30))
        if not batch:
            break
        out.extend(batch)
        nxt = int(batch[-1][0]) + 1
        if nxt <= cur:
            break
        cur = nxt
        if len(batch) < 1000:
            break
    return out


def _ms(value):
    """Accept epoch seconds/ms or an ISO date. Returns ms."""
    v = str(value).strip()
    if v.isdigit():
        n = int(v)
        return n * 1000 if n < 10 ** 11 else n
    dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    return int(dt.timestamp() * 1000)


def stop_touch(p):
    """G6: did price TRADE THROUGH the stop, not merely close under it?

    Three recorded events gave touch +171.55 vs close +0.00, and on 2026-12-04 a
    gap ran 68.76 -> 57.61: the close rule sold the low and sold late. So the
    executable stop reads the LOW of each hourly candle and fires on the first
    one at/below stop_price. Returns (fails, info).
    """
    fails = []
    try:
        stop = float(p["stop_price"])
        start = _ms(p["entered_at"])
    except Exception as e:
        return [f"G6 stop-touch: unmeasurable ({e})"], ""
    end = _ms(p["exited_at"]) if p.get("exited_at") else int(datetime.now().timestamp() * 1000)
    symbol = str(p.get("stop_symbol") or STOP_SYMBOL_DEFAULT)
    try:
        bars = _klines(symbol, start, end)
    except Exception as e:
        return [f"G6 stop-touch: cannot read {symbol} candles ({e}) -> not 'no touch'"], ""
    if not bars:
        return [f"G6 stop-touch: no {symbol} candles between entry and now"], ""

    low = min(float(b[2]) for b in bars)
    breach = next((b for b in bars if float(b[2]) <= stop), None)
    if breach is None:
        return fails, f"no touch: {symbol} low {low:g} over {len(bars)} hourly candles stayed above stop {stop:g}"

    when = datetime.fromtimestamp(int(breach[0]) / 1000).strftime("%Y-%m-%d %H:%M")
    if not p.get("stopped_at") and not p.get("exited_at"):
        fails.append(f"G6 stop-touch: {symbol} traded {float(breach[2]):g} <= stop {stop:g} "
                     f"at {when} and the position is still open -> exit never recorded")
        return fails, ""
    return fails, (f"touched {symbol} {float(breach[2]):g} <= stop {stop:g} at {when}; "
                   f"exit recorded {p.get('stopped_at') or p.get('exited_at')}")


def stops_report():
    pos, err = load_positions(STATE)
    print("")
    print("=" * 70)
    print("STOP-TOUCH CHECK  (state:", STATE + ")")
    print("=" * 70)
    if err:
        print("FAIL " + err)
        print("VERDICT: FAIL (exit 3) - a stop with no position row cannot be armed")
        return 3
    total = 0
    for i, p in enumerate(pos, 1):
        fails, info = stop_touch(p)
        print("")
        print(f"[{i}] {p.get('pool') or '#' + str(i)}")
        if info:
            print("     " + info)
        for f in fails:
            print("  FAIL " + f)
        if not fails:
            print("  PASS stop armed and intact")
        total += len(fails)
    print("VERDICT:", "PASS" if total == 0 else f"FAIL ({total} stop failure(s))")
    return 0 if total == 0 else 3


KNOWN_FLAGS = {"--stops", "--pools-only", "--state", "--help", "-h"}
FLAG_ALIASES = {"--stop": "--stops"}  # Hermes wording; evaluated, never silently ignored


def reject_unknown_args(argv):
    """Exit 2 on any flag we do not implement.

    Before this, every unknown flag was silently ignored because arguments were read with
    plain "in sys.argv" tests. A caller asking for a check that does not exist got a normal
    report back and read it as that check having run -- a verification that only looks
    independent. Fail closed instead.
    """
    skip = False
    for a in argv[1:]:
        if skip:
            skip = False
            continue
        if a in KNOWN_FLAGS or a in FLAG_ALIASES:
            if a == "--state":
                skip = True
            continue
        if a.startswith("-"):
            print("ERROR: unknown argument %r" % a)
            print("supported: --stops | --pools-only | --state PATH")
            raise SystemExit(2)


def main():
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__ or "meteora_pnl_check.py [--stops|--pools-only] [--state PATH]")
        return 0
    print("Meteora DLMM PnL check @", datetime.now().isoformat())
    print("=" * 70)
    if "--stops" in sys.argv or "--stop" in sys.argv:
        # Read-only, network-light, and BEFORE the pool ranking: a breached stop
        # outranks any number of pool candidates.
        return stops_report()
    pools_report()
    if "--pools-only" in sys.argv:
        return 0
    return gates_report()


if __name__ == "__main__":
    reject_unknown_args(sys.argv)
    state = None
    for i, a in enumerate(sys.argv):
        if a == "--state" and i + 1 < len(sys.argv):
            state = sys.argv[i + 1]
    if state:
        STATE = state
    try:
        rc = main()
    except Exception as e:
        print("FATAL:", e)
        raise SystemExit(1)
    raise SystemExit(rc)
