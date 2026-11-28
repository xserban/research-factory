/* Intuition page. Payload: shell, intuition (services/hub_intuition.py). Every number comes from the payload.
   Interpretations are agent-written readings of why an idea works; they are shown as interpretations, never as findings.
   Tabs: The story (default; chapters from the HUB_CH kit, whole pass) and Interpretations (the review queue, the reviewed
   ones and the concepts). The hash is `tab=list`; a hash with any page state opens Interpretations.
   Review acts (served hub only): POST /ui/act/intuition-review {interpretation_id, verdict: reviewed|wrong, note}. */
HUB.load(['shell', 'intuition']).then(d => {
  const H = HUB.init(d.shell);
  const D = d.intuition || {};
  const main = H.mount({ page: 'intuition', crumb: 'Intuition' });
  const { esc, fmt } = H;
  const M = D.methods || {};
  const C = D.counts || {};
  const Q = D.queue || { items: [], omitted: 0 }, R = D.reviewed || { items: [], omitted: 0 }, K = D.concepts || { items: [], total: 0, omitted: 0, links_omitted: 0 };

  if (!document.getElementById('in-style')) {
    const st = document.createElement('style'); st.id = 'in-style';
    st.textContent = `
.in-tabs+#in-story .ch-sub,#in-story .ch-sub{margin:14px 0 6px;font:500 var(--t-s) var(--f-ui);color:var(--fg)}
.in-tabs{margin:16px 0}
.in-counts{display:flex;flex-wrap:wrap;gap:12px;margin:18px 0 8px}
.in-kpi{background:var(--surface);border-radius:var(--r);padding:12px 16px;min-width:130px}
.in-kpi b{display:block;font:500 var(--t-l) var(--f-mono);color:var(--fg)}
.in-kpi span{font:400 var(--t-xs) var(--f-ui);color:var(--mut)}
.in-card{padding:18px;margin-top:var(--gap)}
.in-tag{display:inline-block;font:400 var(--t-xs) var(--f-mono);color:var(--mut);background:var(--raised);border-radius:var(--r);padding:2px 8px}
.in-text{font:400 var(--t-m) var(--f-ui);margin:10px 0;overflow-wrap:anywhere}
.in-meta{font:400 var(--t-xs) var(--f-ui);color:var(--mut);display:flex;flex-wrap:wrap;gap:4px 14px}
.in-q{margin:10px 0 0;padding:8px 12px;border-left:2px solid var(--acc);background:var(--surface)}
.in-q blockquote{margin:0 0 4px;font:400 var(--t-s) var(--f-ui);overflow-wrap:anywhere}
.in-q .meta{font:400 var(--t-xs) var(--f-mono);color:var(--mut)}
.in-pass{margin:8px 0 0;padding:10px 12px;background:var(--raised);border-radius:var(--r);font:400 var(--t-s) var(--f-ui);white-space:pre-wrap;overflow-wrap:anywhere}
.in-pass mark{background:var(--acc-soft);color:inherit}
.in-act{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:14px}
.in-act input{flex:1 1 220px;min-width:0}
.in-empty{padding:26px 22px;margin-top:var(--gap)}
.in-empty p{margin:0 0 8px;font:400 var(--t-m) var(--f-ui)}
.in-note{color:var(--mut);font:400 var(--t-s) var(--f-ui);margin:6px 0 0}
.in-con{display:grid;grid-template-columns:minmax(120px,240px) minmax(0,1fr);gap:6px 18px;padding:10px 0;border-top:1px solid var(--line)}
.in-con h4{margin:0;font:500 var(--t-s) var(--f-ui);overflow-wrap:anywhere}
@media (max-width:760px){.in-con{grid-template-columns:minmax(0,1fr)}}`;
    document.head.appendChild(st);
  }

  const panel = (what, how) => `<b>What it shows</b> ${what}${how ? `<p><span class=k>How it’s computed.</span> ${esc(how)}</p>` : ''}`;
  const kpi = (v, l) => `<div class="in-kpi"><b>${fmt(v)}</b><span>${esc(l)}</span></div>`;
  const sect = (title, info, body) => `<section class="card in-card">${H.header({ title, infoHtml: info })}${body}</section>`;
  const more = (n, what) => n ? `<p class="in-note">${fmt(n)} more ${esc(what)} not listed here.</p>` : '';
  const hrefOf = r => r.work_id ? `corpus.html#id=${encodeURIComponent(r.work_id)}` : '';

  const quoteHtml = (s, i) => {
    if (s.kind !== 'quote') return `<div class="in-q"><blockquote>${esc(s.reference || '')}</blockquote><div class="meta">cited reference · ${esc(s.role)}${s.link_state ? ' · ' + esc(s.link_state) : ''}</div></div>`;
    const link = s.work_id ? `<a href="${esc(hrefOf(s))}">${esc(s.work_id)}</a>` : '';
    const pass = s.paragraph ? `<button type="button" class="btn" data-pass="${i}" aria-expanded="false">Whole passage</button><div class="in-pass" hidden>${esc(s.paragraph)}${s.paragraph_cut ? ' …' : ''}</div>` : '<span class="meta">The converted passage could not be read.</span>';
    return `<div class="in-q"><blockquote>“${esc(s.quote)}”</blockquote><div class="meta">${link} · anchor ${esc(s.anchor)} · ${esc(s.role)}</div>${pass}</div>`;
  };

  const head = it => `<div class="in-meta"><span class="in-tag">${esc(it.label)}</span><span>${it.subject_kind === 'idea' ? 'Idea' : 'Paper'}: <b>${esc(it.subject_name)}</b></span></div>`;
  const body = it => `${head(it)}<div class="in-text">${esc(it.text)}</div>${it.sources.map((s, i) => quoteHtml(s, i)).join('')}
    <div class="in-meta" style="margin-top:10px"><span>Written by ${esc(it.author)}: ${esc(it.writer)}</span><span>Session ${esc(it.session)}</span>${it.source_stale.length ? '<span>A source document has been replaced since.</span>' : ''}<span class="mono">${esc(it.id)}</span></div>`;

  const queueCard = it => `<article class="card in-card" data-iid="${esc(it.id)}">${body(it)}
    <div class="in-act"><input type="text" maxlength="2000" placeholder="Note (needed if wrong)" aria-label="Note on this interpretation" ${HUB.served ? '' : 'disabled'}>
    <button type="button" class="btn primary" data-verdict="reviewed" ${HUB.served ? '' : 'disabled title="Available in the live hub"'}>Right</button>
    <button type="button" class="btn" data-verdict="wrong" ${HUB.served ? '' : 'disabled title="Available in the live hub"'}>Wrong</button>
    <span class="meta" data-msg aria-live="polite"></span></div></article>`;

  const doneCard = it => { const r = it.review || {}; return `<article class="card in-card">${body(it)}
    <div class="in-meta" style="margin-top:10px"><span>Reviewed ${esc(r.state || it.state)} by ${esc(r.by || '')}${r.self_reviewed ? ' (the author reviewed it)' : ''}</span>${r.note ? `<span>Note: ${esc(r.note)}</span>` : ''}</div></article>`; };

  const emptyHtml = () => `<div class="card in-empty"><p><b>No interpretations have been written yet.</b></p>
    <p>${esc(D.producer || '')}</p>
    <p class="in-note">Confirmed ideas now: ${fmt(C.confirmed_ideas || 0)}. Waiting for an interpretation: ${fmt(C.waiting_targets || 0)}. When some exist, the ones that need your review appear here first.</p></div>`;

  const conceptRow = c => `<div class="in-con"><div><h4>${esc(c.name)}</h4><span class="in-tag">${esc(c.label)}</span>${c.aliases.length ? `<div class="meta">Also: ${esc(c.aliases.join(', '))}</div>` : ''}</div>
    <div>${c.text ? `<div class="in-text" style="margin-top:0">${esc(c.text)}</div>` : ''}${c.source ? `<div class="meta">Source: ${esc(c.source)}</div>` : ''}
    <div class="in-meta" style="margin-top:6px">${c.ideas.length ? 'Used by: ' + c.ideas.map(u => u.kind === 'idea' ? `<span title="${esc(u.node)}">${esc(u.name)}</span>` : `<a href="corpus.html#id=${encodeURIComponent(u.node)}">${esc(u.name)}</a>`).join(', ') : 'No idea uses it yet.'}</div></div></div>`;


  /* ---------- The story: chapters over the payload; a chapter without data is left out ---------- */
  /* Missing from the payload (not added here): the layer and kind of every interpretation beyond the listed queue and
     reviewed items (only review-state totals are exact), the number of interpretations per work across the whole set,
     and the date of each interpretation. Figures from the lists say "listed". */
  const TABS = [['story', 'The story'], ['list', 'Interpretations']];
  const hs0 = H.hash.get();
  let tab = TABS.some(t => t[0] === hs0.get('tab')) ? hs0.get('tab') : [...hs0.keys()].length ? 'list' : 'story';
  let storyView = null;
  function storyChapters() {
    const CH = window.HUB_CH, num = CH.num, xofy = CH.xofy;
    /* whole-number axis ticks for small counts (the kit's default would print 0.5 steps as repeated integers) */
    const bars = (rows, o) => { const m = o.max != null ? o.max : Math.max(0, ...rows.map(r => Math.max(r.value || 0, r.of || 0))); return CH.hbars(rows, { ...o, ticks: Math.max(1, Math.min(5, Math.floor(m))) }); };
    const chs = [], add = c => { c.n = chs.length + 1; chs.push(c); };
    const plural = (n, a, b) => num(n) + ' ' + (n === 1 ? a : b);
    const topN = (m, n) => [...m.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, n);
    const states = [['unreviewed', 'Need your review', 'mut'], ['reviewed', 'Reviewed right', 'inc'], ['wrong', 'Reviewed wrong', 'exc'], ['superseded', 'Replaced', 'dim']];
    const total = states.reduce((a, [k]) => a + (C[k] || 0), 0);
    const listed = [...(Q.items || []), ...(R.items || [])];
    const omitted = (Q.omitted || 0) + (R.omitted || 0);

    /* 1. how many, in which review state */
    if (total > 0 || (C.waiting_targets || 0) > 0) {
      add({ id: 'readings', kicker: 'Interpretations', title: 'Why the ideas work, as read',
        lead: total > 0 ? `${plural(total, 'interpretation is', 'interpretations are')} on record: ${xofy(C.reviewed || 0, total, 'reviewed right')}, ${num(C.unreviewed || 0)} still need${(C.unreviewed || 0) === 1 ? 's' : ''} your review.`
          : `No interpretation is written yet; ${plural(C.waiting_targets || 0, 'target waits', 'targets wait')} for one.`,
        count: plural(total, 'interpretation', 'interpretations'), info: H.info(esc(M.summary || ''), 'About the interpretations'),
        body: (total > 0 ? bars(states.filter(([k]) => C[k] > 0).map(([k, l, t]) => ({ label: l, value: C[k], of: total, tone: t })), { label: 'Interpretations by review state', max: total, unit: 'interpretations' }) : '')
          + `<p class="ch-cap">${plural(C.confirmed_ideas || 0, 'confirmed idea', 'confirmed ideas')}; ${num(C.waiting_targets || 0)} waiting for an interpretation. An interpretation is an agent's reading, never a finding.</p>` });
    }

    /* 2. by layer and by kind (the listed ones) */
    if (listed.length) {
      const lay = new Map(), kind = new Map();
      listed.forEach(it => { lay.set(it.label, (lay.get(it.label) || 0) + 1); const k = it.subject_kind === 'idea' ? 'About an idea' : 'About a paper'; kind.set(k, (kind.get(k) || 0) + 1); });
      add({ id: 'layers', kicker: 'Layers and kinds', title: 'What each reading is about',
        lead: `${plural(listed.length, 'listed interpretation falls', 'listed interpretations fall')} into ${plural(lay.size, 'layer', 'layers')}; ${num(kind.get('About an idea') || 0)} are about an idea and ${num(kind.get('About a paper') || 0)} about a paper.`,
        count: plural(listed.length, 'listed', 'listed'), info: H.info(esc(M.queue || ''), 'About the layers'),
        body: '<p class="ch-sub">By layer label</p>' + bars(topN(lay, 8).map(([l, n]) => ({ label: l, value: n, of: listed.length, tone: 'acc' })), { label: 'Listed interpretations by layer', max: listed.length, unit: 'interpretations' })
          + '<p class="ch-sub">By what they are about</p>' + bars(topN(kind, 2).map(([l, n]) => ({ label: l, value: n, of: listed.length, tone: 'inc' })), { label: 'Listed interpretations by kind', max: listed.length, unit: 'interpretations' })
          + (omitted ? `<p class="ch-cap">${plural(omitted, 'interpretation is', 'interpretations are')} not listed on this page, so these bars count the listed ones only.</p>` : '') });
    }

    /* 3. which works carry them */
    const carry = new Map(), names = new Map();
    listed.forEach(it => {
      const ids = new Set();
      if (it.subject_kind !== 'idea' && it.subject) { ids.add(it.subject); names.set(it.subject, it.subject_name); }
      (it.sources || []).forEach(s => { if (s.work_id) ids.add(s.work_id); });
      ids.forEach(id => carry.set(id, (carry.get(id) || 0) + 1));
    });
    if (carry.size) {
      const nameOf = id => { const w = H.byId && H.byId.get(id); return CH.shortTitle((w && w.title) || names.get(id) || id, 56); };
      const t = topN(carry, 10);
      add({ id: 'works', kicker: 'Which papers', title: 'The papers that carry them',
        lead: `${plural(carry.size, 'paper is', 'papers are')} the subject of, or quoted in, a listed interpretation; “${nameOf(t[0][0])}” most often (${num(t[0][1])}).`,
        count: `top ${num(t.length)}`, info: H.info(esc(M.queue || ''), 'About the papers'),
        body: bars(t.map(([id, n]) => ({ label: nameOf(id), value: n, tone: 'acc', tip: nameOf(id) + ': in ' + n + ' listed interpretations' })), { label: 'Papers by listed interpretations', unit: 'interpretations' }) });
    }

    /* 4. background concepts */
    const CI = K.items || [];
    if ((K.total || 0) > 0 || CI.length) {
      const total = Math.max(K.total || 0, CI.length), links = CI.map(c => [c.name, (c.ideas || []).length]);
      const linked = links.filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).slice(0, 10);
      const lone = CI.filter(c => !(c.ideas || []).length).length;
      const lab = new Map(); CI.forEach(c => lab.set(c.label, (lab.get(c.label) || 0) + 1));
      add({ id: 'concepts', kicker: 'Background concepts', title: 'The notions they lean on',
        lead: `${plural(total, 'background concept is', 'background concepts are')} recorded${linked.length ? `; “${CH.shortTitle(linked[0][0], 40)}” is used by the most ideas (${num(linked[0][1])})` : ''}.`,
        count: plural(total, 'concept', 'concepts'), info: H.info(esc(M.concepts || ''), 'About the concepts'),
        body: (linked.length ? bars(linked.map(([n, k]) => ({ label: CH.shortTitle(n, 56), value: k, tone: 'acc', tip: n + ': used by ' + k })), { label: 'Concepts by the ideas that use them', unit: 'ideas' }) : '')
          + (lab.size ? '<p class="ch-sub">By layer label</p>' + bars(topN(lab, 6).map(([l, n]) => ({ label: l, value: n, of: CI.length, tone: 'inc' })), { label: 'Concepts by layer', max: CI.length, unit: 'concepts' }) : '')
          + `<p class="ch-cap">${xofy(lone, CI.length, 'listed concepts are used by no idea yet')}${(K.omitted || 0) ? `; ${plural(K.omitted, 'concept is', 'concepts are')} not listed` : ''}.</p>` });
    }
    return chs;
  }
  function mountStory() {
    const root = main.querySelector('#in-story');
    if (!root) return;
    const CH = window.HUB_CH;
    const chs = storyChapters();
    if (!chs.length) { root.innerHTML = `<p class="meta">No interpretation or background concept is recorded yet, so there is no story to tell. ${esc(D.producer || '')} The tools that fill it: <b>intuition_next</b>, <b>interpretation_record</b> and <b>concept_propose</b>.</p>`; return; }
    root.innerHTML = `<p class="meta">${CH.num(chs.length)} chapter${chs.length === 1 ? '' : 's'}. Whole-pass figures: this page has no scope bar. Interpretations are agent readings, never findings.</p>` + CH.nav(chs.map(c => ({ id: c.id, n: c.n, label: c.kicker }))) + chs.map(CH.chapter).join('');
    storyView = CH.mount(root, { tip: H.tip });
  }

  const render = () => {
    const none = D.empty;
    if (storyView) { storyView.destroy(); storyView = null; }
    const tabs = '<div class="in-tabs"><div class="seg" role="group" aria-label="Intuition views">' + TABS.map(t => `<button type="button" data-tab="${t[0]}" aria-pressed="${tab === t[0]}">${t[1]}</button>`).join('') + '</div></div>';
    main.innerHTML = H.header({ title: 'Intuition', sub: 'Why the ideas work, as agents read it. Interpretations, not findings.', level: 1, infoHtml: panel('Interpretations of why ideas work, each bound to quotes of its source, with your review of them. An agent wrote every one; none is a finding until you have reviewed it, and even then it stays an interpretation.', M.summary) }) +
      `<div class="in-counts">${kpi(C.unreviewed || 0, 'need your review')}${kpi(C.reviewed || 0, 'reviewed right')}${kpi(C.wrong || 0, 'reviewed wrong')}${kpi(C.superseded || 0, 'replaced')}${kpi(C.concepts || 0, 'background concepts')}</div>` + tabs +
      (tab === 'story' ? '<div id="in-story"></div>' : '') +
      (tab === 'story' ? '' : none ? emptyHtml() : '') +
      (tab === 'story' ? '' : none ? '' : sect('Needs your review', panel('Interpretations nobody has reviewed. Read the reading, then the quotes beside it; open the whole passage to judge it in context.', M.queue),
        (Q.items.length ? Q.items.map(queueCard).join('') : '<p class="in-note">Nothing waits for your review.</p>') + more(Q.omitted, 'interpretations')) +
        sect('Reviewed', panel('Interpretations a human has reviewed, with the reviewer’s note.', M.reviewed),
        (R.items.length ? R.items.map(doneCard).join('') : '<p class="in-note">None reviewed yet.</p>') + more(R.omitted, 'reviewed interpretations'))) +
      (tab === 'story' ? '' : sect('Background concepts', panel('Named notions the interpretations lean on, and the ideas that use each.', M.concepts),
        (K.items.length ? K.items.map(conceptRow).join('') : '<p class="in-note">No background concepts have been recorded.</p>') + more(K.omitted, 'concepts') + more(K.links_omitted, 'links')));
    wire();
    if (tab === 'story') mountStory();
  };

  const wire = () => {
    main.querySelectorAll('[data-tab]').forEach(b => { b.onclick = () => { tab = b.dataset.tab; H.hash.set({ tab: tab === 'story' ? null : tab }); render(); }; });
    main.querySelectorAll('[data-pass]').forEach(b => { b.onclick = () => { const p = b.nextElementSibling; p.hidden = !p.hidden; b.setAttribute('aria-expanded', String(!p.hidden)); }; });
    main.querySelectorAll('article[data-iid]').forEach(card => {
      const msg = card.querySelector('[data-msg]'), note = card.querySelector('input');
      card.querySelectorAll('[data-verdict]').forEach(b => { b.onclick = () => {
        const verdict = b.dataset.verdict;
        if (verdict === 'wrong' && !note.value.trim()) { msg.textContent = 'Say why it is wrong in the note first.'; return; }
        HUB.confirm(msg, verdict === 'wrong' ? 'Record this interpretation as wrong?' : 'Record this interpretation as right?', () => HUB.post('/ui/act/intuition-review', { interpretation_id: card.dataset.iid, verdict, note: note.value })
          .then(r => { msg.textContent = r.ok ? 'Recorded as your review. The page updates on the next build.' : 'Refused: ' + r.message; if (r.ok) card.querySelectorAll('button[data-verdict]').forEach(x => { x.disabled = true; }); }));
      }; });
    });
  };
  render();
});
