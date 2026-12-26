#!/usr/bin/env python3
"""weight_velocity_card.py — renders the Weight-Velocity Tracker card for the
Concentration tab (top section). Reads memory/weight_velocity/state.json.

Hz 2026-12-26. Pure renderer: no fetching, no LLM. Missing data renders as "—"
with a stated reason — never estimated.
"""
import html
import json
import pathlib

WS = pathlib.Path("/home/hanzhong/.openclaw/workspace")
STATE = WS / "memory/weight_velocity/state.json"

DL = "\u2014"


def _n(x, suf="", dg=1):
    if x is None:
        return DL
    return format(x, "." + str(dg) + "f") + suf


def _cls(x):
    if x is None:
        return ""
    return "pos" if x > 0 else ("neg" if x < 0 else "")


def _tbl(head, rows):
    return ('<div class="tablewrap"><table><thead><tr>' + "".join(head) + '</tr></thead><tbody>'
            + rows + '</tbody></table></div>')


def _fold(card):
    """Turn a full card (div.card > h2 + body) into a collapsed <details> block."""
    i = card.find('</h2>')
    if i < 0:
        return card
    head = card[:i + 5].replace('<h2>', '<details><summary style="cursor:pointer;font-size:1.02em;font-weight:600">')
    head = head.replace('</h2>', ' <span class="note">— click to expand</span></summary>')
    body = card[i + 5:]
    k = body.rfind('</div>')
    if k < 0:
        return card
    return head + body[:k] + '</details></div>'


def weight_velocity_html():
    try:
        st = json.loads(STATE.read_text())
    except Exception:
        return ""
    if not st:
        return ""
    dd = st.get("data_dates") or {}
    cov = st.get("coverage") or {}
    scr = st.get("screen") or {}
    core = st.get("core") or []
    short = st.get("shortlist") or []
    adds = st.get("index_additions") or []
    qns = st.get("qqq_top_not_spy") or []
    exp = st.get("exposure") or {}
    lims = st.get("limitations") or []

    names = [c["ticker"] for c in core if c.get("ticker") != "LLY"]
    weak = [c for c in core if c.get("verdict") == "weakening" and c.get("last_two_neg")]
    chals = [s for s in short if s.get("role") == "core challenger"]
    swap_line = ("No swap is warranted: no core name shows two consecutive quarters of relative weakness "
                 "with a challenger that passes Steps 1–2." if not (weak and chals) else
                 "Swap review triggered: " + ", ".join(w["ticker"] for w in weak) + " (two quarters weaker) vs challenger "
                 + ", ".join(c["ticker"] for c in chals) + " — needs approval.")

    # ---- executive description ----
    desc = (
        '<p class="desc"><b>What this is (30 seconds).</b> An index is a winner-growing machine: when a stock rises, '
        'its index weight grows and every index fund is forced to buy more of it. This tracker measures that flow for '
        'our universe — which S&amp;P 500 and Nasdaq-100 names gained the most index weight over the last four quarters, '
        'whether the business confirms the move, and whether any of them should replace a core holding '
        '(' + html.escape(" / ".join(names)) + ', with <b>LLY</b> as the fifth-pillar candidate — the non-AI '
        'diversifier for an otherwise AI-heavy book, not yet held). '
        'It is a discovery signal, not a buy list.</p>'
        '<p class="desc"><b>What it says today.</b> ' + str(scr.get("passed", 0)) + ' name(s) clear the screen '
        '(relative index weight up ≥' + str(scr.get("threshold_rel_w", 25)) + '% over four quarters and rising in at least '
        + str(scr.get("min_quarters_rising", 3)) + ' of the four). '
        + html.escape(swap_line)
        + (((' <b>Index-add watch:</b> ' + html.escape(adds[0]["ticker"]) + ' sits at ' + _n(adds[0].get("qqq_w"), "%", 2)
             + ' of QQQ (rank #' + str(adds[0].get("qqq_rank")) + ') and is not in SPY — track it as an index-add flow, '
             'not a buy signal.') if adds else '')
           + ' <b>Risk to remember:</b> this is trend following — index weight is a lagging signal and sharp reversals '
             'arrive before the four-quarter window registers them.</p>')
        + '<div class="chips">'
        + '<div class="chip"><div class="ck">SPY file</div><div class="cv">' + html.escape(str(dd.get("spy_holdings") or DL)) + '</div></div>'
        + '<div class="chip"><div class="ck">QQQ file</div><div class="cv">' + html.escape(str(dd.get("qqq_holdings") or DL)) + '</div></div>'
        + '<div class="chip"><div class="ck">Prices</div><div class="cv">' + html.escape(str(dd.get("prices") or DL)) + '</div></div>'
        + '<div class="chip"><div class="ck">SPY coverage</div><div class="cv">top ' + str(cov.get("spy_top_n", DL)) + ' (' + _n(cov.get("spy_weight_covered"), "%", 0) + ')</div></div>'
        + '<div class="chip"><div class="ck">Screen pass</div><div class="cv">' + str(scr.get("passed", 0)) + '</div></div>'
        + '<div class="chip"><div class="ck">Auto-refresh</div><div class="cv">06:40 Tue–Sat + 23:40 nightly SGT</div></div>'
        + '</div>'
    )

    # ---- core monitor ----
    core_rows = ""
    bkmap = {p["ticker"]: p for p in ((st.get("book") or {}).get("positions") or [])}
    for c in core:
        _bp = bkmap.get(c["ticker"]) or {}
        core_rows += (
            '<tr><td><b>' + html.escape(c["ticker"]) + '</b>' + (' <span class="note">candidate</span>' if c["ticker"] == "LLY" else '') + '</td>'
            '<td class="num">' + (('0.0% <span class="note">not held</span>') if _bp and not _bp.get("mv")
                                  else _n(_bp.get("w_sleeve"), "%", 1)) + '</td>'
            '<td class="num">' + _n(c.get("spy_w"), "%", 2) + ('' if c.get("spy_rank") is None else ' <span class="note">#' + str(c["spy_rank"]) + '</span>') + '</td>'
            '<td class="num">' + _n(c.get("qqq_w"), "%", 2) + ('' if c.get("qqq_rank") is None else ' <span class="note">#' + str(c["qqq_rank"]) + '</span>') + '</td>'
            + ('<td class="num ' + _cls(c.get("rel_w_4q")) + '">' + _n(c.get("rel_w_4q"), "%", 1) + '</td>'
               if c.get("rel_w_4q") is not None else
               '<td class="num ' + _cls(c.get("rel_ret_vs_spy")) + '">' + _n(c.get("rel_ret_vs_spy"), "%", 1) + ' <span class="note">rel. return</span></td>')
            + '<td class="num ' + _cls(c.get("rel_ret_1m")) + '">' + _n(c.get("rel_ret_1m"), "%", 1) + '</td>'
            '<td class="num ' + _cls(c.get("rel_ret_1q")) + '">' + _n(c.get("rel_ret_1q"), "%", 1) + '</td>'
            + '<td class="num">' + ('—' if c.get("quarters_rising") is None else str(c["quarters_rising"]) + '/4') + '</td>'
            '<td class="note">' + html.escape('; '.join(c.get("confirm_bits") or []) or 'no confirmation data') + '</td>'
            '<td class="' + ('neg' if c.get("verdict") == "weakening" else '') + '">' + html.escape(str(c.get("verdict", DL))) + '</td>'
            '<td class="num">' + _n(c.get("vol20"), "%", 0) + '</td></tr>')
    core_head = ['<th>Core holding</th>', '<th class="num">Book %</th>', '<th class="num">SPY w</th>', '<th class="num">QQQ w</th>',
                 '<th class="num">Rel. weight 4q</th>',
                 '<th class="num">Rel 1M</th>', '<th class="num">Rel 1Q</th>', '<th class="num">Qtrs up (of 4)</th>',
                 '<th>Business confirmation</th>', '<th>Trend</th>', '<th class="num">20d vol</th>']
    core_html = ('<div class="card"><h2>Core monitor — is the index still accumulating our names?</h2>'
                 '<p class="desc">SPY/QQQ weight now (rank), the price-driven change in index weight over four quarters, '
                 'how many of the four quarter-ends that name\'s relative weight rose in (per name, out of 4 - 1/4 means three quarters were down), and whether the business confirms (TTM revenue growth and '
                 'operating-margin change from SEC XBRL; analyst revisions are not available). '
                 'TSM is in neither index (Taiwan issuer) and LLY is not in QQQ, so those weight columns are —. '
                 '<b>TSM is handled as an AI-compute exposure, not an index member:</b> there is no forced index flow to '
                 'follow, so it is measured against the semiconductor complex (SOXX) over 1M / 1Q / 4Q and sized by '
                 'conviction and its own KPIs, like a satellite — never by index weight. TSM files 20-F annually '
                 '(no quarterly SEC XBRL), so no business confirmation.</p>'
                 '<p class="desc"><b>Which horizon matters.</b> The 4-quarter column drives the swap rule (slow enough to '
                 'survive quarterly rebalances). The 1Q column is the swing check — a quarter is the shortest window where '
                 'index-fund rebalancing and earnings guidance actually move weight. The 1M column is the early-warning read '
                 'on a sharp reversal; weekly weight changes are noise and are not shown.</p>'
                 + _tbl(core_head, core_rows)
                 + '<div class="note">Rule: replace a core name only after two consecutive quarters of relative weakness AND '
                 'a clearly better challenger that passes Steps 1–2. Default is hold or monitor.'
                 + ('</div>' if True else '') + '</div>')

    # ---- shortlist ----
    if short:
        sl_rows = ""
        for _i, s in enumerate(short):
            sl_rows += (
                '<tr><td class="num"><b>' + str(_i + 1) + '</b></td>'
                '<td><b>' + html.escape(s["ticker"]) + '</b></td>'
                '<td class="note">' + html.escape(str(s.get("industry") or s.get("name", ""))[:40])
                + '<br><span class="note">' + html.escape(str(s.get("name", ""))[:30]) + '</span></td>'
                '<td class="note">' + html.escape(str(s.get("indices") or s.get("where", ""))) + '</td>'
                '<td class="num">' + _n(s.get("spy_w"), "%", 2) + '</td>'
                '<td class="num">' + _n(s.get("qqq_w"), "%", 2) + '</td>'
                '<td class="num pos">' + _n(s.get("rel_w_4q"), "%", 1) + '</td>'
                '<td class="num">' + str(s.get("quarters_rising", DL)) + '/4</td>'
                '<td class="num">' + str(s.get("confirmations", DL)) + '/2</td>'
                '<td class="note">' + html.escape('; '.join(s.get("confirm_bits") or []) or '—') + '</td>'
                '<td>' + html.escape(str(s.get("role", ""))) + ((' <span class="note">' + html.escape(s["flag"]) + '</span>') if s.get("flag") else '') + '</td></tr>')
        short_html = ('<div class="card"><h2>Emerging weight-velocity candidates — ranked by who could replace a core name</h2>'
                      '<p class="desc">Screen: relative index weight up at least 25% over four quarters and rising in at least '
                      'three of them. <b>Rank = replacement likelihood</b>, not raw momentum: score = 60% index-weight flow '
                      '(capped at +200%), 25% business confirmation (revenue growth + operating margin), 15% breadth '
                      '(in both SPY and QQQ, i.e. two forced-buying pools). Ties fall back to relative weight change. '
                      'Maximum ten names. A name that clears the screen but not the business confirmation stays a monitor — '
                      'the screen is momentum, a lagging discovery signal, not proof of quality.</p>'
                      + _tbl(['<th class="num">Rank</th>', '<th>Ticker</th>', '<th>What it does (SEC industry)</th>',
                              '<th>Index</th>', '<th class="num">SPY w</th>', '<th class="num">QQQ w</th>',
                              '<th class="num">Rel. weight 4q</th>', '<th class="num">Qtrs up (of 4)</th>',
                              '<th class="num">Confirm</th>', '<th>Evidence</th>', '<th>Role</th>'], sl_rows)
                      + '</div>')
    else:
        short_html = ('<div class="card"><h2>Emerging weight-velocity candidates — the screen</h2>'
                      '<p class="desc">No name in the tracked universe cleared the screen this run '
                      '(relative index weight up ≥25% over four quarters and rising in at least three). '
                      'That is a valid result: the threshold is deliberately hard.</p></div>')

    # ---- index additions ----
    add_rows = ""
    def _sr(v, suf="%"):
        if v is None:
            return DL
        return ('+' if v > 0 else '') + ('%.1f' % v) + suf
    for a in adds:
        _since = a.get("since_listing_rel")
        _young = a.get("rel_w_4q") is None
        add_rows += ('<tr><td><b>' + html.escape(a.get("ticker", "")) + '</b></td><td class="num">' + _n(a.get("qqq_w"), "%", 2)
                     + '</td><td class="num">#' + str(a.get("qqq_rank", DL)) + '</td><td>'
                     + ('in SPY' if a.get("in_spy") else 'not in SPY') + '</td>'
                     + '<td class="num">' + _sr(a.get("rel_w_4q")) + '</td>'
                     + '<td class="num">' + ('—' if a.get("quarters_rising") is None else str(a["quarters_rising"]) + '/4') + '</td>'
                     + '<td class="num ' + _cls(a.get("rel_ret_4q")) + '">' + _sr(a.get("rel_ret_4q")) + '</td>'
                     + '<td class="num ' + _cls(a.get("rel_ret_1q")) + '">' + _sr(a.get("rel_ret_1q")) + '</td>'
                     + '<td class="num ' + _cls(a.get("rel_ret_1m")) + '">' + _sr(a.get("rel_ret_1m")) + '</td>'
                     + '<td class="num ' + _cls(_since) + '">' + _sr(_since) + ' <span class="note">since ' + html.escape(str(a.get("listed") or DL)) + '</span></td>'
                     + '<td>' + html.escape(str(a.get("trend") or DL)) + '</td></tr>')
    _young_notes = ['<b>' + html.escape(str(a.get("ticker"))) + '</b> listed ' + html.escape(str(a.get("listed") or DL))
                    + ' (' + str(a.get("history_days") or 0) + ' trading days) — no four-quarter window yet, so the 4q columns are —; '
                    'its momentum is read from the 1Q/1M relative return and since-listing relative return instead.'
                    for a in adds if a.get("rel_w_4q") is None]
    qns_rows = ""
    for q in qns[:10]:
        qns_rows += ('<tr><td><b>' + html.escape(q.get("ticker", "")) + '</b></td><td class="note">' + html.escape(str(q.get("name", ""))[:36])
                     + '</td><td class="num" style="text-align:center">' + _n(q.get("qqq_w"), "%", 2) + '</td><td class="num" style="text-align:center">#' + str(q.get("qqq_rank", DL)) + '</td></tr>')
    adds_html = ('<div class="card"><h2>Index additions at significant weight — track them, do not chase them</h2>'
                 '<p class="desc"><b>Why this matters.</b> Your instinct is right: an index addition at a big weight is a '
                 'different signal from a price-driven weight gain. Index funds must buy the new member, so the weight '
                 'arrives without the business having passed our Steps 1–2. It belongs on a watchlist; it does not earn a '
                 'position. Example today: <b>SPCX</b> sits at <b>' + _n(adds[0].get("qqq_w") if adds else None, "%", 2)
                 + ' of QQQ (rank #' + str(adds[0].get("qqq_rank") if adds else DL) + ')</b> and is not in SPY. '
                 'Under the v2 rules a new name starts only as a satellite at 0.5% with written KPI proof.</p>'
                 + _tbl(['<th>Recent index addition</th>', '<th class="num">QQQ weight</th>', '<th class="num">QQQ rank</th>', '<th>In SPY</th>', '<th class="num">Rel. weight 4q</th>', '<th class="num">Qtrs up (of 4)</th>', '<th class="num">Rel. ret 4q vs QQQ</th>', '<th class="num">Rel 1Q</th>', '<th class="num">Rel 1M</th>', '<th class="num">Since listing vs QQQ</th>', '<th>Trend</th>'], add_rows)+ (('<div class="note">' + ' '.join(_young_notes) + ' New additions can become the next winners, but the weight ' 'jump itself is index-driven, not a business signal: read the trend columns as momentum evidence only, and ' 'require Steps 1-2 before any position.</div>') if _young_notes else '')
                 + '<h2 style="margin-top:14px">QQQ top 25 names that are not in SPY</h2>'
                 + _tbl(['<th>Ticker</th>', '<th>Name</th>', '<th class="num" style="text-align:center">QQQ weight</th>', '<th class="num" style="text-align:center">QQQ rank</th>'], qns_rows)
                 + '</div>')

    # ---- risk ----
    risk_html = ('<div class="card" style="border-left:6px solid #b45309"><h2>Risk — what the winner-grows machine does to you</h2>'
                 '<p class="desc"><b>1. Index concentration is not a safety margin.</b> The top weights in SPY and QQQ are '
                 'already the biggest they have been in decades. "Winner grows" means the index is passively adding to what '
                 'has worked — so any benchmark-hugging position you hold is a momentum position whether you call it that or not.</p>'
                 '<p class="desc"><b>2. Trend following reverses sharply.</b> Momentum is a lagging signal: the screen buys '
                 'names after the move. Sharp reversals (a guidance miss, a regulatory shock, a rate move, a crowded '
                 'exit) arrive before the 4-quarter window registers them, and weight-velocity then turns negative exactly '
                 'when the crowded trade is being unwound. The stop is the thesis KPI and the 4-quarter re-check, not the trend.</p>'
                 '<p class="desc"><b>3. Mechanical flows cut both ways.</b> An index add at significant weight (SPCX in QQQ '
                 'at ' + _n(adds[0].get("qqq_w") if adds else None, "%", 2) + ') creates forced buying that later becomes forced '
                 'selling if it is removed or capped — index funds do not ask about valuation.</p>'
                 '<p class="desc"><b>4. What we do about it.</b> Concentration raises amplitude (tracking error), not alpha: '
                 'alpha only appears if per-name conviction is measurably better than the basket. Replace a core name only after '
                 'two consecutive quarters of relative weakness AND a challenger that passes Steps 1–2; new names start at '
                 '0.5% as satellites, never as core.</p></div>')

    # ---- exposure ----
    _ratio = exp.get("ratio")
    _assign = exp.get("assignment_exposure")
    exp_html = ('<div class="card"><h2>Volatility &amp; exposure check (information only)</h2>'
                '<div class="chips">'
                + ('<div class="chip"><div class="ck">Exposure</div><div class="cv ' + ('neg' if (_ratio or 0) > 1.1 else '') + '">' + _n(_ratio, "x", 2) + '</div></div>' if _ratio is not None else '')
                + ('<div class="chip"><div class="ck">Short-put assignment exposure</div><div class="cv">' + _n((_assign or 0) * 100, "%", 0) + '</div></div>' if _assign is not None else '')
                + '<div class="chip"><div class="ck">SPY 20d vol</div><div class="cv">' + _n(exp.get("vol20_spy"), "%", 0) + '</div></div>'
                + '<div class="chip"><div class="ck">QQQ 20d vol</div><div class="cv">' + _n(exp.get("vol20_qqq"), "%", 0) + '</div></div>'
                + "".join('<div class="chip"><div class="ck">' + html.escape(c["ticker"]) + ' 20d vol</div><div class="cv">'
                          + _n(c.get("vol20"), "%", 0) + '</div></div>' for c in core)
                + '</div>'
                '<div class="note">Exposure ratio (equity market value incl. any leverage ÷ total account value): '
                + (('$' + '{:,.0f}'.format(exp.get("equity_mv") or 0) + ' ÷ $' + '{:,.0f}'.format(exp.get("total_account_value") or 0)
                    + ' = ' + _n(_ratio, "x", 2) + '; '
                    + ('SGOV $' + '{:,.0f}'.format(exp.get("cash_mv")) + ' counted as cash; ' if exp.get("cash_mv") else '')
                    + 'short-put notional not tracked; ') if _ratio is not None else '')
                + html.escape(str(exp.get("ratio_note") or "not available")) + '. '
                'Normal max 1.1x, hard ceiling 1.2x with explicit approval; the ceiling is not a target and no volatility '
                'target is set.</div></div>')

    # ---- method / limits ----
    lim_html = ('<div class="card"><h2>Method &amp; data limits</h2>'
                '<p class="desc">' + html.escape(str(st.get("method", ""))) + '</p>'
                '<ul class="desc">' + "".join('<li>' + html.escape(x) + '</li>' for x in lims) + '</ul>'
                '<div class="note">Quarter-ends used: ' + html.escape(', '.join(st.get("quarter_ends") or [])) + '. ' + '</div></div>')

    # ---- current book (shares from portfolio.json x latest close) ----
    bk = st.get("book") or {}
    book_html = ""
    if bk.get("positions"):
        rows = ""
        for p2 in bk["positions"]:
            rows += ('<tr><td><b>' + html.escape(p2["ticker"]) + '</b></td>'
                     '<td class="num" style="text-align:center">' + ('{:,}'.format(int(p2["shares"])) if p2.get("shares") is not None else '—') + '</td>'
                     '<td class="num" style="text-align:center">' + ('$' + '{:,.2f}'.format(p2["price"]) if p2.get("price") else '—') + '</td>'
                     '<td class="num" style="text-align:center">' + ('$' + '{:,.0f}'.format(p2["mv"]) if p2.get("mv") else '$0') + '</td>'
                     '<td class="num" style="text-align:center">' + _n(p2.get("w_sleeve"), "%", 1) + '</td></tr>')
        rows += ('<tr><td><b>Total sleeve</b></td><td class="num" style="text-align:center"></td><td class="num" style="text-align:center"></td>'
                 '<td class="num" style="text-align:center"><b>$' + '{:,.0f}'.format(bk.get("sleeve_mv") or 0) + '</b></td><td class="num" style="text-align:center">100.0%</td></tr>')
        _cash = bk.get("cash") or {}
        if _cash.get("mv"):
            rows += ('<tr><td><b>' + html.escape(_cash.get("ticker", "SGOV")) + '</b> <span class="note">cash</span></td>'
                     '<td class="num" style="text-align:center">' + '{:,}'.format(int(_cash["shares"])) + '</td>'
                     '<td class="num" style="text-align:center">$' + '{:,.2f}'.format(_cash["price"]) + '</td>'
                     '<td class="num" style="text-align:center">$' + '{:,.0f}'.format(_cash["mv"]) + '</td>'
                     '<td class="num" style="text-align:center">—</td></tr>')
        _oc = bk.get("other_cash_mv")
        if _oc is not None and _oc != 0:
            _tv0 = ((st.get("exposure") or {}).get("total_account_value")) or None
            rows += ('<tr><td><b>Other cash</b> <span class="note">liquid, not in SGOV</span></td>'
                     '<td class="num" style="text-align:center">—</td>'
                     '<td class="num" style="text-align:center">—</td>'
                     '<td class="num" style="text-align:center">$' + '{:,.0f}'.format(_oc) + '</td>'
                     '<td class="num" style="text-align:center">'
                     + (_n(100.0 * _oc / _tv0, "%", 1) if _tv0 else "—") + '</td></tr>')
        _exp = st.get("exposure") or {}
        if _exp.get("total_account_value"):
            _tv = _exp["total_account_value"]
            rows += ('<tr><td><b>Total account</b> <span class="note">declared</span></td><td class="num" style="text-align:center"></td><td class="num" style="text-align:center"></td>'
                     '<td class="num" style="text-align:center"><b>$' + '{:,.0f}'.format(_tv) + '</b></td>'
                     '<td class="num" style="text-align:center">' + _n(100.0 * (bk.get("sleeve_mv") or 0) / _tv, "%", 1) + ' <span class="note">invested</span></td></tr>')
            rows += ('<tr><td><b>Equity + SGOV</b></td><td class="num" style="text-align:center"></td><td class="num" style="text-align:center"></td>'
                     '<td class="num" style="text-align:center">$' + '{:,.0f}'.format(bk.get("total_mv") or 0) + '</td>'
                     '<td class="num" style="text-align:center">' + _n(100.0 * (bk.get("total_mv") or 0) / _tv, "%", 1) + '</td></tr>')
        pdate = next((p2.get("price_date") for p2 in bk["positions"] if p2.get("price_date")), DL)
        _ex0 = st.get("exposure") or {}
        sgd_line = ""
        if _ex0.get("sgd_total") and _ex0.get("usdsgd"):
            sgd_line = ('<div style="margin:14px 0 4px;font-size:0.98em"><b>SGD equivalent</b> '
                        '<b>SGD ' + '{:,.0f}'.format(_ex0["sgd_total"]) + '</b>'
                        ' <span class="note">= USD ' + '{:,.0f}'.format(_ex0.get("total_account_value") or 0)
                        + ' x USD/SGD ' + ('%.4f' % _ex0["usdsgd"]) + ' (' + html.escape(str(_ex0.get("usdsgd_source") or ""))
                        + ', ' + html.escape(str(_ex0.get("usdsgd_date") or "")) + ')</span></div>')
        book_html = ('<div class="card"><h2>Current book — what the concentration actually is</h2>'
                     + _tbl(['<th>Holding</th>', '<th class="num" style="text-align:center">Shares</th>', '<th class="num" style="text-align:center">Close</th>',
                             '<th class="num" style="text-align:center">Market value (USD)</th>', '<th class="num" style="text-align:center">% of sleeve</th>'], rows)
                     + sgd_line + '<div class="note">Share counts as given by Hz on ' + html.escape(str(bk.get("shares_as_of") or DL))
                     + ', valued at the ' + html.escape(str(pdate)) + ' close (no look-through to options, cash or margin). '
                     'LLY is the fifth-pillar candidate with 0 shares — the diversifier for an AI-heavy book; a new pillar '
                     'starts as a 0.5% satellite only after its KPIs are confirmed and with approval. SGOV is treated as cash; '
                     'Other cash is the residual of the declared total after equity and SGOV (cash not parked in SGOV; '
                     'it may include option premium or margin, which are not tracked separately). '
                     'short-put notional is not tracked here. Total account value is the USD figure declared in portfolio.json '
                     '(converted from the SGD statement figure), so the invested share and the exposure ratio are approximate.'
                     '</div></div>')

    return ('<div class="sectitle cn">Weight-velocity tracker — is index weight moving toward our names?</div>'
            + '<div class="card" style="border-left:6px solid #8b1f52">' + desc + '</div>'
            + book_html + core_html + short_html + adds_html + risk_html + exp_html + lim_html)
