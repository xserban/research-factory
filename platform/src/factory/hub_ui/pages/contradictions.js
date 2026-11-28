/* Contradictions page. Payload: shell, contradictions (services/hub_contradictions.py). Every count comes from the payload.
   Read-only: an agent proposes a pair, the researcher decides on the command line. Tabs: The story (default, chapters
   from the payload with the HUB_CH kit) and All pairs. Hash: tab, state, topic; a hash with state or topic and no tab
   opens All pairs, as before the story tab existed. */
HUB.load(['shell', 'contradictions']).then(d => {
  const H = HUB.init(d.shell);
  const C = d.contradictions || {};
  const main = H.mount({ page: 'contradictions', crumb: 'Contradictions' });
  const { esc, fmt } = H;
  const M = C.methods || {};
  const COUNTS = C.counts || {};
  const TOPICS = C.topics || [];

  if (!document.getElementById('ct-style')) {
    const st = document.createElement('style'); st.id = 'ct-style';
    st.textContent = `
.ct-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:22px 0 14px}
.ct-topic{margin-top:26px}
.ct-topic h3{margin:0 0 8px;font:500 var(--t-m) var(--f-ui)}
.ct-pair{padding:16px 18px;margin-top:var(--gap)}
.ct-head{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:8px}
.ct-state{font:500 var(--t-xs) var(--f-ui);padding:2px 8px;border-radius:var(--r);background:var(--raised);color:var(--mut)}
.ct-state.accepted{background:var(--acc-soft);color:var(--acc)}
.ct-state.rejected,.ct-state.stale{color:var(--dim)}
.ct-sides{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}
.ct-side{background:var(--surface);border-radius:var(--r);padding:12px 14px}
.ct-side h4{margin:0 0 6px;font:500 var(--t-s) var(--f-ui);overflow-wrap:anywhere}
.ct-quote{margin:6px 0;padding-left:10px;border-left:2px solid var(--acc);overflow-wrap:anywhere}
.ct-para{white-space:pre-line;margin:8px 0 0;font:400 var(--t-s) var(--f-ui);color:var(--mut);overflow-wrap:anywhere}
.ct-para mark{background:var(--acc-soft);color:var(--fg)}
.ct-cmd{margin-top:10px;font:400 var(--t-xs) var(--f-mono);color:var(--mut);overflow-wrap:anywhere}
.ct-empty{color:var(--dim);font:400 var(--t-m) var(--f-ui);padding:30px 8px;text-align:center}
.ct-tabs{margin:18px 0}
.ct-story .ch-sub{margin:14px 0 6px;font:500 var(--t-s) var(--f-ui);color:var(--fg)}
.ct-dv-row{display:grid;grid-template-columns:minmax(7rem,13rem) minmax(0,1fr) minmax(7rem,auto);column-gap:12px;align-items:center;margin:0 0 9px}
.ct-dv-lab{font:400 var(--t-s)/1.3 var(--f-ui);color:var(--fg);overflow-wrap:anywhere}
.ct-dv-track{position:relative;height:16px}
.ct-dv-track::before{content:"";position:absolute;left:50%;top:-3px;bottom:-3px;border-left:1px solid var(--line)}
.ct-dv-track .l,.ct-dv-track .r{position:absolute;top:0;bottom:0;border-radius:3px;background:var(--c)}
.ct-dv-track .l{right:50%;transform-origin:100% 50%}
.ct-dv-track .r{left:50%}
.ct-dv-val{font:400 var(--t-xs)/1.3 var(--f-mono);color:var(--mut)}
.ct-list{margin:0;padding-left:18px;max-width:68ch}.ct-list li{margin:0 0 6px}
@media (max-width:700px){.ct-dv-row{grid-template-columns:1fr}}`;
    document.head.appendChild(st);
  }

  const STATES = [['all', 'All'], ['proposed', 'Proposed'], ['accepted', 'Accepted'], ['rejected', 'Rejected'], ['stale', 'Stale']];
  const TABS = [['story', 'The story'], ['pairs', 'All pairs']];
  const st = { state: 'all', topic: null, tab: 'story' };
  const readHash = () => {
    const p = H.hash.get();
    st.state = STATES.some(s => s[0] === p.get('state')) ? p.get('state') : 'all';
    st.topic = p.get('topic') || null;
    st.tab = TABS.some(t => t[0] === p.get('tab')) ? p.get('tab') : (p.get('state') || p.get('topic')) ? 'pairs' : 'story';
  };
  const writeHash = () => H.hash.set({ state: st.state === 'all' ? null : st.state, topic: st.topic });
  let storyView = null;

  const panel = (what, how) => `<b>What it shows</b> ${what}${how ? `<p><span class=k>How it’s computed.</span> ${esc(how)}</p>` : ''}`;
  const PROPOSED_INFO = 'An agent found the two claims in different papers and quoted both exactly. The platform checked each quote against its paragraph. Nothing is settled until you decide.';

  /* the quote is marked inside its paragraph by the payload's span (computed as the platform matches quotes); both parts are escaped */
  function paragraph(side) {
    const p = side.paragraph || '', m = side.mark;
    if (!p) return '<p class="ct-para meta">The paragraph is not available for this claim.</p>';
    if (!Array.isArray(m) || m.length !== 2) return `<p class="ct-para">${esc(p)}</p>`;
    return `<p class="ct-para">${esc(p.slice(0, m[0]))}<mark>${esc(p.slice(m[0], m[1]))}</mark>${esc(p.slice(m[1]))}</p>`;
  }
  function sideCard(label, side) {
    const kind = [side.claim_type, side.direction].filter(Boolean).join(' · ');
    return `<div class="ct-side"><h4>${esc(label)}. ${esc(side.title || side.work_id)}</h4>` +
      `<div class="meta mono">${esc(side.work_id)}${side.anchor ? ' · ' + esc(side.anchor) : ''}${kind ? ' · ' + esc(kind) : ''}</div>` +
      `<blockquote class="ct-quote">${esc(side.quote)}</blockquote>${paragraph(side)}</div>`;
  }
  function pairCard(p) {
    const stateInfo = p.state === 'proposed' ? ' ' + H.info(PROPOSED_INFO, 'About a proposed pair') : '';
    return `<article class="card ct-pair" id="pair-${esc(p.id)}"><div class="ct-head"><span class="ct-state ${esc(p.state)}">${esc(p.state)}</span>${stateInfo}<span class="meta mono">${esc(p.id)}</span></div>` +
      (p.note ? `<p>${esc(p.note)}</p>` : '') +
      `<div class="ct-sides">${sideCard('A', p.a)}${sideCard('B', p.b)}</div>` +
      (p.state === 'proposed' ? `<div class="ct-cmd">To decide: <code>${esc(p.decide.confirm)}</code> or <code>${esc(p.decide.reject)}</code></div>` : '') +
      `<details class="ct-cmd"><summary>Start a spar from this pair</summary>` +
      `<div>Hypothesis: ${esc(p.seed.hypothesis)}</div><div>Papers: <span class="mono">${esc(p.seed.selection.include.join(', '))}</span></div>` +
      `<div><a class="btn" href="${esc(HUB.chatHref({include: p.seed.selection.include, only: true, hyp: p.seed.hypothesis, kind: 'spar', mode: 'prepare'}))}">Spar this pair</a> <span class="meta">opens the Chat page with these two papers; nothing is recorded until you order it there.</span></div></details></article>`;
  }

  function pairsView() {
    const total = COUNTS.all || 0;
    const chips = STATES.map(([k, l]) => `<button type="button" class="chip" data-state="${k}" aria-pressed="${st.state === k}">${esc(l)} <span class="n">${fmt(k === 'all' ? total : (COUNTS[k] || 0))}</span></button>`).join('');
    const shown = TOPICS.map(t => ({ ...t, pairs: t.pairs.filter(p => st.state === 'all' || p.state === st.state) }))
      .filter(t => t.pairs.length && (!st.topic || t.topic === st.topic));
    const body = !total
      ? '<div class="card ct-empty">No contradiction is proposed yet. Ask Claude for the Contradictions mode of the chat skill.</div>'
      : !shown.length ? '<div class="card ct-empty">No pair in this state.</div>'
      : shown.map(t => `<section class="ct-topic"><h3>${esc(t.topic)} <span class="meta">${fmt(t.pairs.length)}</span></h3>${t.pairs.map(pairCard).join('')}</section>`).join('');
    const topicBar = TOPICS.length > 1 ? `<div class="ct-bar"><span class="meta">Topic</span><button type="button" class="chip" data-topic="" aria-pressed="${!st.topic}">All</button>${TOPICS.map(t => `<button type="button" class="chip" data-topic="${esc(t.topic)}" aria-pressed="${st.topic === t.topic}">${esc(t.topic)} <span class="n">${fmt(t.count)}</span></button>`).join('')}</div>` : '';
    return `<div class="ct-bar">${chips}</div>${topicBar}${body}`;
  }
  function wirePairs() {
    main.querySelectorAll('[data-state]').forEach(el => { el.onclick = () => { st.state = el.dataset.state; writeHash(); draw(); }; });
    main.querySelectorAll('[data-topic]').forEach(el => { el.onclick = () => { st.topic = el.dataset.topic || null; writeHash(); draw(); }; });
  }

  /* ---------- The story: chapters from the payload (HUB_CH kit); a chapter without data is left out ---------- */
  /* Dates: a pair carries `proposed` ({at, by, kind}) and `decided` (the latest human decision: at, by, kind, decision,
     rationale). An older payload has neither; the date a pair was proposed is then read from its id. Not in the payload:
     how many times a claim was re-proposed. */
  const CROCK = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
  const idDate = id => {
    const m = /^[a-z]{2,4}_([0-9A-HJKMNP-TV-Z]{26})$/.exec(String(id || ''));
    if (!m) return '';
    let t = 0; for (const c of m[1].slice(0, 10)) t = t * 32 + CROCK.indexOf(c);
    const d = new Date(t), y = d.getUTCFullYear();
    return y >= 2000 && y <= 2200 ? d.toISOString().slice(0, 10) : '';
  };
  const dayOf = at => String(at || '').slice(0, 10);
  const msOf = at => Date.parse(String(at || '').replace(' ', 'T'));
  const proposedDay = p => (p.proposed && p.proposed.at) ? dayOf(p.proposed.at) : idDate(p.id);
  const median = a => { const v = [...a].sort((x, y) => x - y), m = v.length >> 1; return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2; };
  const daysText = d => d < 1 ? 'under a day' : (Math.round(d) === 1 ? '1 day' : Math.round(d) + ' days');
  const storyTab = () => '<div id="ct-story" class="ct-story"></div>';
  const storyDraw = {};
  const SN = { proposed: 'Proposed', accepted: 'Accepted', rejected: 'Rejected', stale: 'Stale' };
  /* two-sided bars from zero: `neg` to the left, `pos` to the right, both on one scale; rows [{label, neg, pos, text}] */
  function diverging(rows, max, label, negTone, posTone) {
    const CH = window.HUB_CH;
    return '<figure class="ch-plot" data-reveal role="group" aria-label="' + esc(label) + '">' + rows.map(r => {
      const w = v => CH.clampPct(v, max) / 2;
      const aria = r.label + ': ' + r.text;
      return '<div class="ct-dv-row"><div class="ct-dv-lab">' + esc(r.label) + '</div><div class="ct-dv-track">' +
        (r.neg > 0 ? '<span class="l ch-mark ch-grow" style="width:' + w(r.neg) + '%;--c:' + CH.tone(negTone) + '" tabindex="0" role="img" aria-label="' + esc(aria) + '" data-tip="' + esc(aria) + '"></span>' : '') +
        (r.pos > 0 ? '<span class="r ch-mark ch-grow" style="width:' + w(r.pos) + '%;--c:' + CH.tone(posTone) + '" tabindex="0" role="img" aria-label="' + esc(aria) + '" data-tip="' + esc(aria) + '"></span>' : '') +
        '</div><div class="ct-dv-val">' + esc(r.text) + '</div></div>';
    }).join('') + '</figure>';
  }
  function storyChapters() {
    const CH = window.HUB_CH, num = CH.num, pctT = CH.pctText, xofy = CH.xofy;
    const chs = [], add = c => { c.n = chs.length + 1; chs.push(c); };
    const pairs = [];
    TOPICS.forEach(t => (t.pairs || []).forEach(p => pairs.push({ ...p, topic: t.topic })));
    const N = pairs.length;
    if (!N) return chs;
    const plural = (n, a, b) => num(n) + ' ' + (n === 1 ? a : b);
    const by = {}; STATES.slice(1).forEach(([k]) => { by[k] = pairs.filter(p => p.state === k).length; });
    const live = N - by.stale, decided = by.accepted + by.rejected;
    const inf = t => H.info(t, 'About this chapter');

    /* how many, and in which state */
    add({ id: 'pairs', kicker: 'How many', title: 'Pairs of conflicting claims',
      lead: plural(N, 'pair of conflicting claims is', 'pairs of conflicting claims are') + ' recorded: ' + [by.proposed + ' proposed', by.accepted + ' accepted', by.rejected + ' rejected', by.stale + ' stale'].filter(x => !x.startsWith('0 ')).join(', ') + '. Whole-pass figures: no scope applies here.',
      count: xofy(by.proposed, N, 'still proposed'), info: inf(M.pairs || ''),
      link: { href: '#tab=pairs', text: 'All pairs' },
      body: CH.hbars(STATES.slice(1).map(([k]) => ({ label: SN[k], value: by[k], of: N, tone: k === 'accepted' ? 'inc' : k === 'rejected' ? 'exc' : k === 'proposed' ? 'acc' : 'dim' })), { label: 'Pairs by state', max: N }) +
        '<p class="ch-cap">An agent proposes a pair; only a human decision makes it accepted or rejected. A stale pair has a claim that is no longer live.</p>' });

    /* how each was resolved: human decisions come first */
    const withDecision = pairs.filter(p => p.decided && p.decided.by);
    const humanDec = withDecision.filter(p => p.decided.kind === 'human').length;
    const whoRows = (() => {
      const m = {};
      withDecision.forEach(p => { const k = p.decided.by + ' (' + (p.decided.kind || 'unknown') + ')'; m[k] = (m[k] || 0) + 1; });
      return Object.entries(m).sort((a, b) => (b[0].endsWith('(human)') - a[0].endsWith('(human)')) || b[1] - a[1] || (a[0] < b[0] ? -1 : 1))
        .map(([k, v]) => ({ label: k, value: v, of: withDecision.length, tone: k.endsWith('(human)') ? 'inc' : 'mut' }));
    })();
    const reasons = withDecision.filter(p => p.decided.rationale);
    add({ id: 'resolution', kicker: 'Resolution', title: 'What you decided',
      lead: live ? xofy(decided, live, 'live pairs are decided') + ': ' + num(by.accepted) + ' accepted and ' + num(by.rejected) + ' rejected; ' + num(by.proposed) + ' wait for your decision.' : 'No live pair: every pair is stale.',
      count: xofy(decided, live, 'decided'), info: inf('A pair is accepted or rejected only by a human decision; the platform and the agent never decide one.' + (withDecision.length ? ' Who decided, and the reason given, are read from the recorded decision.' : ' This payload does not say who decided or when.')),
      link: { href: '#state=proposed', text: 'Pairs waiting for you' },
      body: (decided ? diverging([{ label: 'Your decisions', neg: by.rejected, pos: by.accepted, text: num(by.rejected) + ' rejected · ' + num(by.accepted) + ' accepted (of ' + num(decided) + ' decided)' }], Math.max(by.accepted, by.rejected, 1), 'Rejected against accepted pairs', 'exc', 'inc') : '') +
        (live ? CH.hbars([{ label: 'Decided', value: decided, of: live, tone: 'inc' }, { label: 'Waiting for you', value: by.proposed, of: live, tone: 'acc' }], { label: 'Live pairs: decided and waiting', max: live }) : '') +
        (withDecision.length ? '<p class="ch-sub">Who decided</p><p class="ch-cap">' + num(humanDec) + ' of ' + num(withDecision.length) + ' decisions are by a human; an agent never decides a pair.</p>' + CH.hbars(whoRows, { label: 'Decisions by who made them', max: withDecision.length }) : '') +
        (reasons.length ? '<p class="ch-sub">The reasons given</p><ul class="ct-list">' + reasons.slice(0, 8).map(p => '<li><span class="meta mono">' + esc(p.id) + '</span> ' + esc(p.decided.decision === 'reject' ? 'rejected' : 'accepted') + ' by ' + esc(p.decided.by) + ' on ' + esc(dayOf(p.decided.at)) + ': <q>' + esc(p.decided.rationale) + '</q></li>').join('') + '</ul>' + (reasons.length > 8 ? '<p class="ch-cap">' + num(reasons.length - 8) + ' more in the pairs view.</p>' : '') : '') +
        (by.proposed ? '<p class="ch-sub">Waiting for your decision</p><ul class="ct-list">' + pairs.filter(p => p.state === 'proposed').slice(0, 8).map(p => '<li><span class="meta mono">' + esc(p.id) + '</span> ' + esc(p.topic) + ': ' + esc(p.a.title || p.a.work_id) + ' against ' + esc(p.b.title || p.b.work_id) + '</li>').join('') + '</ul>' + (by.proposed > 8 ? '<p class="ch-cap">' + num(by.proposed - 8) + ' more in the pairs view.</p>' : '') : '') });

    /* kinds: topic and claim type */
    const topicRows = TOPICS.filter(t => (t.pairs || []).length).map(t => ({ label: t.topic, value: t.pairs.length, of: N, tone: 'acc' }));
    const kind = p => {
      const ts = [p.a.claim_type, p.b.claim_type];
      return ts.every(Boolean) ? [...new Set(ts)].sort().map(x => H.pretty(x)).join(' and ') : '';
    };
    const kinds = {}; let unlabelled = 0;
    pairs.forEach(p => { const k = kind(p); if (k) kinds[k] = (kinds[k] || 0) + 1; else unlabelled++; });
    const kindRows = Object.entries(kinds).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([k, n]) => ({ label: k, value: n, of: N, tone: 'acc' }));
    if (unlabelled && kindRows.length) kindRows.push({ label: 'Not recorded', value: unlabelled, of: N, tone: 'dim' });
    add({ id: 'kinds', kicker: 'Kinds', title: 'What the disagreements are about',
      lead: plural(topicRows.length, 'topic holds', 'topics hold') + ' the ' + plural(N, 'pair', 'pairs') + (kindRows.length ? '; ' + plural(Object.keys(kinds).length, 'kind of claim', 'kinds of claim') + ' are set against each other' : '') + '.',
      count: plural(topicRows.length, 'topic', 'topics'), info: inf(M.topic || ''),
      body: '<p class="ch-sub">By topic</p>' + CH.hbars(topicRows.slice(0, 12), { label: 'Pairs per topic', max: N }) +
        (topicRows.length > 12 ? '<p class="ch-cap">' + num(topicRows.length - 12) + ' more topics in the pairs view.</p>' : '') +
        (kindRows.length ? '<p class="ch-sub">By kind of claim</p>' + CH.hbars(kindRows.slice(0, 12), { label: 'Pairs per kind of claim', max: N }) : '') });

    /* which works and claims recur */
    const wk = {}, cl = {};
    pairs.forEach(p => [p.a, p.b].forEach(s => {
      const w = wk[s.work_id] || (wk[s.work_id] = { id: s.work_id, title: s.title, pairs: new Set() });
      w.pairs.add(p.id);
      const k = s.ref || (s.work_id + '|' + s.quote);
      const c = cl[k] || (cl[k] = { key: k, work: s.title || s.work_id, quote: s.quote, pairs: new Set() });
      c.pairs.add(p.id);
    }));
    const wRows = Object.values(wk).sort((a, b) => b.pairs.size - a.pairs.size || (a.id < b.id ? -1 : 1));
    const cRows = Object.values(cl).sort((a, b) => b.pairs.size - a.pairs.size || (a.key < b.key ? -1 : 1));
    const clip = (t, n) => { t = String(t || ''); return t.length > n ? t.slice(0, n).replace(/\s+\S*$/, '') + '…' : t; };
    add({ id: 'works', kicker: 'Works and claims', title: 'Where the disagreements recur',
      lead: num(wRows.length) + ' works and ' + num(cRows.length) + ' claims are involved; ' + CH.shortTitle(wRows[0].title || wRows[0].id, 40) + ' is in the most pairs (' + num(wRows[0].pairs.size) + ').',
      count: xofy(wRows[0].pairs.size, N, 'pairs, the most for one work'), info: inf('Each pair names two works and one claim in each. A work or a claim that sits in several pairs is counted once per pair.'),
      link: { href: 'corpus.html', text: 'Corpus' },
      body: '<p class="ch-sub">Works in the most pairs</p>' + CH.hbars(wRows.slice(0, 10).map(w => ({ label: CH.shortTitle(w.title || w.id, 40), value: w.pairs.size, of: N, tone: 'acc', href: 'corpus.html#id=' + encodeURIComponent(w.id), tip: (w.title || w.id) + ': ' + xofy(w.pairs.size, N, 'pairs') })), { label: 'Pairs per work', max: N }) +
        '<p class="ch-sub">Claims in the most pairs</p>' + (cRows[0].pairs.size > 1
          ? CH.hbars(cRows.filter(c => c.pairs.size > 1).slice(0, 8).map(c => ({ label: clip(c.quote, 70), value: c.pairs.size, of: N, tone: 'acc', note: c.work, tip: c.quote })), { label: 'Pairs per claim', max: N })
          : '<p class="ch-cap">Every claim sits in exactly one pair.</p>') });

    /* over time: when each pair was proposed and, where recorded, when it was decided */
    const dated = pairs.map(p => ({ p, d: proposedDay(p) })).filter(x => x.d);
    if (dated.length) {
      const decDays = pairs.filter(p => p.decided && p.decided.at).map(p => ({ p, d: dayOf(p.decided.at) }));
      const days = [...new Set(dated.map(x => x.d).concat(decDays.map(x => x.d)))].sort();
      const month = days.length > 31;
      const keyOf = d => month ? d.slice(0, 7) : d;
      const keys = [...new Set(days.map(keyOf))];
      const count = (xs, k) => xs.filter(y => keyOf(y.d) === k).length;
      const tn = k => k === 'accepted' ? 'inc' : k === 'rejected' ? 'exc' : k === 'proposed' ? 'acc' : 'dim';
      const series = decDays.length
        ? [{ key: 'proposed', label: 'Proposed', tone: 'acc', values: keys.map(k => count(dated, k)) }, { key: 'decided', label: 'Decided', tone: 'inc', values: keys.map(k => count(decDays, k)) }]
        : STATES.slice(1).map(([k]) => ({ key: k, label: SN[k], tone: tn(k), values: keys.map(x => dated.filter(y => y.p.state === k && keyOf(y.d) === x).length) })).filter(s => s.values.some(v => v));
      const lags = pairs.filter(p => p.proposed && p.proposed.at && p.decided && p.decided.at).map(p => (msOf(p.decided.at) - msOf(p.proposed.at)) / 86400000).filter(v => isFinite(v) && v >= 0);
      storyDraw.time = w => CH.columns({ width: w, label: decDays.length ? 'Pairs proposed and decided per ' + (month ? 'month' : 'day') : 'Pairs proposed per ' + (month ? 'month' : 'day') + ', by state', unit: 'pairs', cats: keys.map(x => ({ label: x.slice(month ? 2 : 5), long: x })), series });
      const first = dated.map(x => x.d).sort();
      add({ id: 'time', kicker: 'Over time', title: decDays.length ? 'When pairs were proposed and decided' : 'When pairs were proposed',
        lead: plural(dated.length, 'pair was', 'pairs were') + ' proposed between ' + first[0] + ' and ' + first[first.length - 1] + (dated.length < N ? '; ' + num(N - dated.length) + ' have no date' : '') + (decDays.length ? '; ' + plural(decDays.length, 'pair was', 'pairs were') + ' decided' + (lags.length ? ', median ' + daysText(median(lags)) + ' after being proposed' : '') : '') + '.',
        count: xofy(dated.length, N, 'dated'), info: inf(decDays.length ? 'Proposal and decision times are the ones recorded with each event. The time to a decision is the gap between the two, for pairs with both; a pair decided more than once counts its latest human decision. Pairs with no date are left out.' : 'The date is the one in the pair id (when it was first proposed). Colours show the pair’s state today; this payload has no decision dates.'),
        body: CH.slot('time', 'Pairs over time') + CH.legend(series.map(s => ({ label: s.label, tone: s.tone, n: s.values.reduce((a, b) => a + b, 0) }))), draw: storyDraw.time });
    }
    return chs;
  }
  function mountStory() {
    const root = main.querySelector('#ct-story');
    if (!root) return;
    const CH = window.HUB_CH;
    const chs = storyChapters();
    if (!chs.length) { root.innerHTML = '<p class="meta">No contradiction is recorded yet, so there is no story to tell. The tool <code>contradiction_propose</code> (the Contradictions mode of the chat skill) records pairs; you decide them on the command line.</p>'; return; }
    root.innerHTML = '<p class="meta">' + CH.num(chs.length) + ' chapters, from how many pairs there are to when they were proposed and decided. Whole-pass figures: no scope applies here.</p>' +
      CH.nav(chs.map(c => ({ id: c.id, n: c.n, label: c.kicker }))) + chs.map(CH.chapter).join('');
    const draw = {}; chs.forEach(c => { if (c.draw) draw[c.id] = c.draw; });
    storyView = CH.mount(root, { tip: H.tip, draw });
  }

  function draw() {
    if (storyView) { storyView.destroy(); storyView = null; }
    const head = H.header({ title: 'Contradictions', sub: 'Pairs of claims from different papers that disagree.', level: 1, infoHtml: panel('Pairs an agent proposed, each with both exact quotes and their paragraphs, and what you decided.', M.pairs) });
    const tabs = '<div class="ct-tabs"><div class="seg" role="group" aria-label="Contradictions views">' + TABS.map(t => '<button type="button" aria-pressed="' + (st.tab === t[0]) + '" data-tab="' + t[0] + '">' + t[1] + '</button>').join('') + '</div></div>';
    main.innerHTML = head + tabs + (st.tab === 'story' ? storyTab() : pairsView());
    main.querySelectorAll('[data-tab]').forEach(b => { b.onclick = () => { st.tab = b.dataset.tab; if (st.tab === 'story') { st.state = 'all'; st.topic = null; } H.hash.set(st.tab === 'story' ? { tab: '', state: '', topic: '' } : { tab: 'pairs' }); draw(); }; });
    if (st.tab === 'story') mountStory(); else wirePairs();
  }
  readHash(); draw();
  window.addEventListener('hashchange', () => { readHash(); draw(); });
  document.addEventListener('hub:theme', draw);
});
