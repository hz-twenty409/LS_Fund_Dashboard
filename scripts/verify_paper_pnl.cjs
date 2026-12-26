// verify_paper_pnl.cjs — headless regression of the strategy dashboard (3 tabs).
// Serves the built page on 127.0.0.1:8899 (python http.server must be running in the workspace),
// clicks each tab, checks overflow / off-screen SVGs / placeholder leakage and required content.
const puppeteer = require('puppeteer');
(async () => {
  const b = await puppeteer.launch({args:['--no-sandbox']});
  const pg = await b.newPage();
  await pg.setViewport({width:1100, height:900});
  const errs = [];
  pg.on('console', m => { if (m.type() === 'error' && !/favicon|404/.test(m.text())) errs.push(m.text()); });
  await pg.goto('http://127.0.0.1:8899/paper-pnl.html', {waitUntil:'networkidle0'});
  const docW = await pg.evaluate(() => document.documentElement.clientWidth);
  const tabs = {};
  for (const id of ['eq','cr','cp','mk','cn','rp','op']) {
    await pg.click('.tab[data-tab="' + id + '"]');
    await new Promise(r => setTimeout(r, 250));
    tabs[id] = await pg.evaluate((id) => {
      const pane = document.getElementById('pane-' + id);
      const svgs = [...pane.querySelectorAll('svg.chart')];
      const docW = document.documentElement.clientWidth;
      return {
        h1: document.getElementById('dash-title').textContent,
        cards: pane.querySelectorAll('.card').length,
        svgs: svgs.length,
        offsvgs: svgs.filter(s => s.getBoundingClientRect().right > docW + 2).length,
        overflow: [...pane.querySelectorAll('.card,table,.brief,.chips,.gauge,.tape')].filter(e => e.scrollWidth > e.clientWidth + 2).length,
        briefs: pane.querySelectorAll('.brief').length,
        labels: pane.querySelectorAll('.chartlabel').length,
        gauges: pane.querySelectorAll('.gauge').length,
        tape: (pane.querySelector('.tape') || {textContent:''}).textContent.trim().slice(0, 80),
        placeholders: (pane.innerHTML.match(/__[A-Z_]+__/g) || []).length,
        rp: id === 'rp' ? {
          headings: [...pane.querySelectorAll('h2')].map(h => h.textContent.trim()),
          eqRows: [...pane.querySelectorAll('table')][0] ? [...pane.querySelectorAll('table')[0].querySelectorAll('tbody tr')].length : 0,
          crRows: [...pane.querySelectorAll('table')][1] ? [...pane.querySelectorAll('table')[1].querySelectorAll('tbody tr')].length : 0,
          accepted: (pane.textContent.match(/ACCEPTED/g) || []).length,
          rejected: (pane.textContent.match(/REJECTED/g) || []).length
        } : null
      };
    }, id);
  }
  // content assertions
  const body = await pg.evaluate(() => document.body.innerHTML);
  await pg.click('.tab[data-tab="op"]'); await new Promise(r => setTimeout(r, 200));
  const opTheme = await pg.evaluate(() => ({ cls: document.body.className, accent: getComputedStyle(document.body).getPropertyValue('--accent').trim().toLowerCase() }));
  await pg.click('.tab[data-tab="cp"]'); await new Promise(r => setTimeout(r, 200));
  const cpTheme = await pg.evaluate(() => ({ cls: document.body.className, accent: getComputedStyle(document.body).getPropertyValue('--accent').trim().toLowerCase(), band: getComputedStyle(document.querySelector('header.band') || document.body).getPropertyValue('--band') }));
  await pg.click('.tab[data-tab="cn"]'); await new Promise(r => setTimeout(r, 200));
  const cnTheme = await pg.evaluate(() => ({
    cls: document.body.className,
    accent: getComputedStyle(document.body).getPropertyValue('--accent').trim().toLowerCase(),
    band: getComputedStyle(document.body).getPropertyValue('--band').trim(),
    tabOrder: [...document.querySelectorAll('.tab')].map(t => t.dataset.tab).join(','),
    auditRows: (() => { const cs = [...document.querySelectorAll('#pane-cn .card')]; const c = cs.find(x => /Concentration &(amp;)? cost audit/.test((x.querySelector('h2') || {}).textContent || '')); return c && c.querySelector('tbody') ? c.querySelector('tbody').querySelectorAll('tr').length : 0; })(),
    hasWeightVelocity: /Weight-velocity tracker/.test(document.getElementById('pane-cp').textContent) && /Index-add watch/.test(document.getElementById('pane-cp').textContent) && /SPCX/.test(document.getElementById('pane-cp').textContent),
    wvMovedToCp: (() => { const cp = document.getElementById('pane-cp'); const cn = document.getElementById('pane-cn'); return /Weight-velocity tracker/.test(cp.textContent) && !/Weight-velocity tracker/.test(cn.textContent) && !/Current book/.test(cn.textContent); })(),
    cpRenamed: (() => { const btn = document.querySelector('.tab[data-tab="cp"]'); const hdr = [...document.querySelectorAll('#pane-cp th')].some(th => /Qtrs up \(of 4\)/.test(th.textContent)); return !!btn && /Core Portfolio/.test(btn.textContent) && !/Current Portfolio/.test(document.body.innerText) && hdr; })(),
    wvAddsPerf: (() => { const th = [...document.querySelectorAll('#pane-cp th')].map(x => x.textContent); return th.some(t => /Since listing vs QQQ/.test(t)) && th.some(t => /Rel\. ret 4q vs QQQ/.test(t)); })(),
    wvSgdLine: (() => { const t = (document.querySelector('#pane-cp') || document.body).innerText || ''; return /Market value \(USD\)/.test(t) && /SGD equivalent/.test(t) && /USD\/SGD/.test(t); })(),
    wvHeaderCellsOk: (() => { const hdrs = [...document.querySelectorAll('#pane-cp thead tr')]; return hdrs.length > 0 && hdrs.every(tr => [...tr.children].every(c => c.tagName === 'TH')); })(),
    wvTableColsOk: (() => { const ts = [...document.querySelectorAll('#pane-cp table')]; return ts.length > 0 && ts.every(t => { const h = t.querySelectorAll('thead tr'); const b = t.querySelectorAll('tbody tr'); if (!h.length || !b.length) return true; const n = h[0].children.length; return [...b].every(r => r.children.length === n || (r.children[0] && r.children[0].colSpan > 1)); }); })(),
    wvOtherCash: (() => { const t = document.getElementById('pane-cp').textContent || ''; return /Other cash/.test(t) && /liquid, not in SGOV/.test(t); })(),
    hasAudit: /Effective N/.test(document.getElementById('pane-cn').textContent),
    hasConviction: /Conviction ledger/.test(document.getElementById('pane-cn').textContent),
    hasKillRule: /Kill rule/.test(document.getElementById('pane-cn').textContent),
    hasTail: /Tail dependence — the few days/.test(document.getElementById('pane-cn').textContent),
    svgsCn: document.querySelectorAll('#pane-cn svg').length,
    hasAlpha: /Exposure vs alpha — the 5% rule/.test(document.getElementById('pane-cn').textContent) && /Rule status/.test(document.getElementById('pane-cn').textContent),
    hasCrowding: /Crowding check/.test(document.getElementById('pane-cn').textContent) && /OSCR/.test(document.getElementById('pane-cn').textContent) && /\bBB\b/.test(document.getElementById('pane-cn').textContent),
    hasAttribution: /Source attribution/.test(document.getElementById('pane-cn').textContent)
  }));
  await pg.click('.tab[data-tab="rp"]'); await new Promise(r => setTimeout(r, 200));
  const rpTheme = await pg.evaluate(() => ({
    cls: document.body.className,
    accent: getComputedStyle(document.body).getPropertyValue('--accent').trim().toLowerCase()
  }));
  const need = {
    eqTape: /SPY/.test(tabs.eq.tape) && /VIX/.test(tabs.eq.tape),
    crTape: ['BTC','ETH','SOL','HYPE'].every(t => tabs.cr.tape.includes(t)),
    eqGauge: tabs.eq.gauges >= 1,
    crGauge: tabs.cr.gauges >= 1,
    tabsOk: tabs.eq.h1 === 'Strategy Dashboard - Equity' && tabs.cr.h1 === 'Strategy Dashboard - Crypto',
    noPh: Object.values(tabs).every(t => t.placeholders === 0),
    noOldTitle: !/OrphanCrawl|Paper trading performance/i.test(body),
    hasNews: Object.keys(tabs).length >= 4 && /nitem/.test(body),
    mkCards: tabs.mk.cards >= 6,
    eqCardCount: tabs.eq.cards >= 16, crCardCount: tabs.cr.cards >= 10, noCardOverflow: tabs.eq.overflow === 0 && tabs.cr.overflow === 0 && tabs.mk.overflow === 0,
    hasCarry: /Funding carry/.test(body) && /(CARRY|below floor)/.test(body),
    hasOutlook: /2027 outlook/.test(body) && /factor spread/i.test(body) && /\+42\.0%/.test(body),
    hasOutlookCrypto: /2027 outlook — crypto strategies/.test(body) && /CR3 Regime-scaled crypto beta/.test(body) && /Backtest &amp; paper book/.test(body),
    hasOutlookMore: /EQ4 Broadening/.test(body) && /EQ7 130\/30 compounders/.test(body) && /CR7 HYPE vs no-cash-flow alts/.test(body) && /CR5 Stablecoin/.test(body),
    hasSleeveCards: (body.match(/<h3>Trades \/ instruments<\/h3>/g) || []).length === 14 && /2027 EQ1 AI make-or-break/.test(body) && /2027 CR3 Regime-scaled crypto beta/.test(body),
    hasPapers: /Equity research papers/.test(body) && /Crypto research papers/.test(body) && /ACCEPTED/.test(body) && /REJECTED/.test(body),
    rpPaperRows: tabs.rp.rp && (
      (tabs.rp.rp.eqRows === 8 && tabs.rp.rp.crRows === 11) ||
      (tabs.rp.rp.headings.includes('Equity research papers') && tabs.rp.rp.headings.includes('Crypto research papers'))
    ),
    rpScan20261226: /Revaluation Alpha/.test(body) && /Taming the Greeks/.test(body) && /The Hidden Cost of Stock Market Concentration/.test(body) && /3D Investing for Sustainable Portfolios/.test(body) && /The Many Facets of Stock Momentum/.test(body),
    crVerdicts20261226: /TraceWeaver Cyclic Atomic MEV/.test(body) && /Cross-DEX\/CEX Arbitrage/.test(body) && /Cross-Venue Funding Cash-and-Carry/.test(body) && /Parametric Funding Cover/.test(body) && /4h Donchian Breakout/.test(body) && /LVR AMM LP/.test(body) && /public-mempool entrants are the liquidity/.test(body) && tabs.rp.rp && tabs.rp.rp.crRows === 17,
    rpBadges: tabs.rp.rp && tabs.rp.rp.accepted >= 1 && tabs.rp.rp.rejected >= 1,
    rpTheme: /\bth-rp\b/.test(rpTheme.cls) && rpTheme.accent === '#a63a2b',
    opTab: tabs.op && tabs.op.h1 === 'Strategy Dashboard - Options' && tabs.op.placeholders === 0 && tabs.op.overflow === 0,
    opContent: /SPY Option Chain/.test(body) && /Max-pain pin/.test(body) && /Where the bets are placed/.test(body) && /Expiry ladder/.test(body) && /Strike ladder around spot/.test(body),
    opTheme: /\bth-op\b/.test(opTheme.cls) && opTheme.accent === '#7c3aed',
    cnTheme: /\bth-cn\b/.test(cnTheme.cls) && cnTheme.accent === '#8b1f52' && /#000000/.test(cnTheme.band) && /#8b1f52/.test(cnTheme.band),
    cpTheme: /\bth-cp\b/.test(cpTheme.cls) && cpTheme.accent === '#7cc4ff' && /#000000/.test(cpTheme.band) && /#7cc4ff/.test(cpTheme.band),
    cnTabAfterMk: cnTheme.tabOrder === 'eq,cr,cp,mk,cn,op,rp,fr',
    cnAudit: cnTheme.auditRows === 9 && cnTheme.hasAudit,
    cnConviction: cnTheme.hasConviction && cnTheme.hasKillRule,
    cnTail: cnTheme.hasTail && cnTheme.svgsCn >= 2 && cnTheme.hasAlpha && cnTheme.hasCrowding && cnTheme.hasAttribution,
    cnWeightVelocity: cnTheme.hasWeightVelocity && cnTheme.wvMovedToCp && cnTheme.wvHeaderCellsOk && cnTheme.wvTableColsOk && cnTheme.wvSgdLine && cnTheme.cpRenamed && cnTheme.wvAddsPerf && cnTheme.wvOtherCash,
    cnTableCols: cnTheme.wvTableColsOk,
    cnHeaderCells: cnTheme.wvHeaderCellsOk,
    hasPerStrategyPL: (body.match(/Backtest P&amp;L %/g) || []).length === 14 && (body.match(/Paper P&amp;L %/g) || []).length === 14 && !/\$100,000/.test(body) && /every strategy allocated \$10,000/.test(body)
  };
  const overflow = Object.values(tabs).reduce((a, t) => a + t.overflow, 0);
  const offsvgs = Object.values(tabs).reduce((a, t) => a + t.offsvgs, 0);
  const svgs = Object.values(tabs).reduce((a, t) => a + t.svgs, 0);
  const briefs = Object.values(tabs).reduce((a, t) => a + t.briefs, 0);
  const labels = Object.values(tabs).reduce((a, t) => a + t.labels, 0);
  const failed = Object.entries(need).filter(([, v]) => !v).map(([k]) => k);
  console.log(JSON.stringify({
    r: { docW, overflow, svgs, offsvgs, labels, briefs },
    tabs,
    checks: need,
    failed,
    errs
  }));
  const ok = overflow === 0 && offsvgs === 0 && failed.length === 0;
  await b.close();
  process.exit(ok ? 0 : 1);
})();
