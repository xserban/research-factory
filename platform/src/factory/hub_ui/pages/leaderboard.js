/* Leaderboard page. Payload: shell, leaderboard (services/hub_leaderboard.py). One entry per final row of the
   results miner; the page ranks them again over the rows whose source paper is in scope (HS-20, HS-22) with the
   same steps as `rank()` in the service. Row keys: w work, p published, t task, m model (named), mr model as
   extracted, mh how an own name was set, r role, d/s/x [as extracted, as merged] dataset/setting/metric,
   v value, vr value as extracted, g averaging, ac data access as stated, ap effective access, q quote, a anchor.
   Tabs: "The story" (default; one chapter per task in HUB_CH style, then a chapter on comparability) and "Tables"
   (the ranked tables). Hash: tab, task, metric (a task or metric alone opens the tables), plus the scope.* keys. */
HUB.load(['shell', 'leaderboard']).then(d => {
  const H = HUB.init(d.shell);
  const L = d.leaderboard || {};
  const main = H.mount({ page: 'leaderboard', crumb: 'Leaderboard' });
  const { esc, fmt } = H;
  const SC = window.HUB_SCOPE;
  const ROWS = L.rows || [], WORKS = L.works || [], M = L.methods || {}, K = L.constants || {};
  const TITLES = L.titles || {};
  const VOC = L.vocabulary || {};

  if (!document.getElementById('lb-style')) {
    const st = document.createElement('style'); st.id = 'lb-style';
    st.textContent = `
.lb-sel{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:14px 0}
.lb-card{padding:16px 18px 10px;margin-top:var(--gap)}
.lb-card h3{margin:0 0 6px;font:500 var(--t-m) var(--f-ui)}
.lb-tbl{overflow-x:auto}
.lb-tbl td.r,.lb-tbl th.r{text-align:right}
.lb-val{all:unset;cursor:pointer;font:400 var(--t-s) var(--f-mono);color:var(--acc);border-bottom:1px dotted var(--acc)}
.lb-val:hover,.lb-val:focus-visible{color:var(--fg)}
.lb-q td{background:var(--raised);font:400 var(--t-s) var(--f-ui)}
.lb-q blockquote{margin:4px 0;color:var(--mut)}
.lb-dot{border-bottom:1px dotted var(--dim);cursor:help}
.lb-hidden{color:var(--exc);font:400 var(--t-s) var(--f-ui);margin:8px 0}
.lb-empty{color:var(--dim);font:400 var(--t-m) var(--f-ui);padding:30px 8px;text-align:center}
.lb-vocab{font:400 var(--t-xs) var(--f-ui);color:var(--mut);margin:4px 0}
.lb-tabs{margin:14px 0 4px}
.lb-story .ch-sub{margin:0 0 8px;font:500 var(--t-s) var(--f-ui);color:var(--fg)}
.lb-story .ch-hb-bar.lb-range{left:var(--x0);right:auto;width:var(--w)}
.lb-story .lb-med{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--fg);border-radius:1px;left:var(--x)}
.lb-story .lb-sub{margin-top:6px}`;
    document.head.appendChild(st);
  }

  const st = { tab: 'story', task: '', metric: '', open: new Set() };
  const TABS = [['story', 'The story'], ['tables', 'Tables']];
  let storyView = null;
  const readHash = () => {
    const p = HUB.hash.get(); st.task = p.get('task') || ''; st.metric = p.get('metric') || '';
    st.tab = TABS.some(t => t[0] === p.get('tab')) ? p.get('tab') : (st.task || st.metric) ? 'tables' : 'story';
  };
  const writeHash = () => HUB.hash.set({ tab: st.tab === 'story' && !st.task && !st.metric ? null : st.tab, task: st.task, metric: st.metric });
  const panel = (what, how) => `<b>What it shows</b> ${what}<p><span class=k>How it’s computed.</span> ${esc(how)}</p>`;
  const num = v => (+v).toFixed(3);
  const paper = w => `<a href="#" data-open="${esc(w)}" title="${esc(TITLES[w] || w)}">${esc(String(w).replace(/^rf:/, '').split('-')[0])}</a>`;
  const tipped = (pair, label) => pair[0] !== pair[1]
    ? `<span class="lb-dot" title="${esc('as extracted: ' + (pair[0] || '(empty)') + ' → as merged: ' + pair[1])}">${esc(label || pair[1])}</span>`
    : esc(label || pair[1]);
  const modelCell = r => r.mh
    ? `<span class="lb-dot" title="${esc('as extracted: ' + r.mr + '. Named by rule: ' + (M.names || ''))}">${esc(r.m)}</span>`
    : esc(r.m);

  /* The same steps as hub_leaderboard.rank(): best per (model, paper), public only, at least K.min_models. */
  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0); /* code-point order, as the service sorts */
  function rank(works) {
    const own = new Map(), base = new Map();
    let hb = 0, ho = 0;
    for (const r of ROWS) {
      if (works && !works.has(r.w)) { if (r.r === 'baseline') hb++; else if (r.r === 'own') ho++; continue; }
      if (r.ap !== 'public') continue;
      if (r.r === 'own') {
        const key = JSON.stringify([r.t, r.x[1], r.d[1], r.s[1]]);
        if (!own.has(key)) own.set(key, new Map());
        const slot = own.get(key), who = JSON.stringify([r.m, r.w]);
        if (!slot.has(who) || r.v > slot.get(who).v) slot.set(who, r);
      } else if (r.r === 'baseline') {
        const name = r.m.replace(/\s+/g, ' ').trim(), key = JSON.stringify([name, r.t, r.x[1], r.d[1], r.s[1]]);
        if (!base.has(key)) base.set(key, new Map());
        const slot = base.get(key);
        if (!slot.has(r.w) || r.v > slot.get(r.w).v) slot.set(r.w, r);
      }
    }
    const tables = [];
    for (const [key, slot] of own) {
      if (slot.size < K.min_models) continue;
      const [task, metric, dataset, setting] = JSON.parse(key);
      const top = [...slot.values()].sort((a, b) => b.v - a.v || cmp(a.m, b.m) || cmp(a.w, b.w));
      tables.push({ task, metric, dataset, setting, models: slot.size, top: top.slice(0, K.top) });
    }
    tables.sort((a, b) => cmp(a.task, b.task) || cmp(a.metric, b.metric) || b.models - a.models || cmp(a.dataset, b.dataset) || cmp(a.setting, b.setting));
    const baselines = [];
    for (const [key, slot] of base) {
      if (slot.size < K.min_papers) continue;
      const [model, task, metric, dataset, setting] = JSON.parse(key);
      const vs = [...slot.values()].map(r => r.v).sort((a, b) => a - b), n = vs.length;
      const median = n % 2 ? vs[(n - 1) / 2] : (vs[n / 2 - 1] + vs[n / 2]) / 2;
      baselines.push({ model, task, metric, dataset, setting, papers: n, median, min: vs[0], max: vs[n - 1] });
    }
    baselines.sort((a, b) => b.papers - a.papers || cmp(a.model, b.model) || cmp(a.task, b.task) || cmp(a.metric, b.metric) || cmp(a.dataset, b.dataset) || cmp(a.setting, b.setting));
    return { tables, baselines, hiddenBaseline: hb, hiddenOwn: ho };
  }

  function view() {
    const sc = SC ? SC.current() : {};
    const res = SC ? SC.apply(WORKS, w => w.published, sc, { includeUndated: SC.includeUndated() }) : null;
    const inSet = res ? new Set(res.inScope.map(w => w.id)) : null;
    const scoped = !!(SC && SC.active(sc));
    return { res, rk: rank(scoped ? inSet : null), scoped };
  }

  function evidence(r) {
    return `<tr class="lb-q"><td colspan="5"><blockquote class="quote">“${esc(r.q || 'No quote recorded.')}”</blockquote>` +
      `<span class="meta">${paper(r.w)} · as extracted: ${esc(r.vr)} · anchor ${esc(r.a || 'none')} · access ${esc(r.ac || 'not stated')}</span></td></tr>`;
  }

  function tableCard(t) {
    const rows = t.top.map((r, i) => {
      const id = `${t.task}|${t.metric}|${t.dataset}|${t.setting}|${r.m}|${r.w}`;
      return `<tr><td class="r">${i + 1}</td><td>${modelCell(r)}</td>` +
        `<td class="r"><button type="button" class="lb-val" data-ev="${esc(id)}" aria-expanded="${st.open.has(id)}">${num(r.v)}</button></td>` +
        `<td>${esc(r.g)}</td><td>${paper(r.w)}</td></tr>` + (st.open.has(id) ? evidence(r) : '');
    }).join('');
    const sample = ROWS.find(x => x.d[1] === t.dataset && x.s[1] === t.setting && x.x[1] === t.metric) || { d: [t.dataset, t.dataset], s: [t.setting, t.setting], x: [t.metric, t.metric] };
    return `<section class="card lb-card"><h3>${tipped(sample.d)} · ${tipped(sample.s)} · ${tipped(sample.x)}</h3>` +
      `<p class="meta">${esc(t.task)} · ${fmt(t.models)} models${t.models > t.top.length ? `, top ${fmt(t.top.length)} shown` : ''}</p>` +
      `<div class="lb-tbl"><table class="t"><thead><tr><th class="r">#</th><th>Model</th><th class="r">Value</th><th>Averaging</th><th>Paper</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
  }


  /* ---------- the story: one chapter per task, then comparability (HUB_CH kit; local plot helpers) ---------- */
  const CH = window.HUB_CH;
  const f3 = v => String(+(+v).toFixed(3));
  const cap = s => String(s).charAt(0).toUpperCase() + String(s).slice(1);
  const tableName = t => [t.dataset, t.setting, t.metric].filter(Boolean).join(' · ');
  const short = w => String(w).replace(/^rf:/, '').split('-')[0];
  /* Bars from zero for values that are not whole numbers (the kit's hbars prints integers): same markup and classes. */
  function vbars(rows, label) {
    const sc = CH.niceScale(Math.max(0, ...rows.map(r => r.hi == null ? r.value : r.hi)), 5);
    const grid = sc.ticks.map(v => `<i style="left:${CH.clampPct(v, sc.max)}%"></i>`).join('');
    const axis = sc.ticks.map(v => `<span style="left:${CH.clampPct(v, sc.max)}%">${esc(f3(v))}</span>`).join('');
    const body = rows.map((r, i) => {
      const mark = r.hi == null
        ? `<span class="ch-mark ch-grow ch-hb-bar" style="width:${CH.clampPct(r.value, sc.max)}%;--c:${CH.tone(r.tone || 'acc')}" tabindex="0" role="img" aria-label="${esc(r.label + ': ' + f3(r.value))}" data-tip="${esc(r.tip)}"></span>`
        : `<span class="ch-mark ch-grow ch-hb-bar lb-range" style="--x0:${CH.clampPct(r.lo, sc.max)}%;--w:${Math.max(0.6, CH.clampPct(r.hi, sc.max) - CH.clampPct(r.lo, sc.max))}%;--c:${CH.tone(r.tone || 'acc')}" tabindex="0" role="img" aria-label="${esc(r.label + ': ' + r.text)}" data-tip="${esc(r.tip)}"></span><i class="lb-med" style="--x:${CH.clampPct(r.value, sc.max)}%" aria-hidden="true"></i>`;
      return `<div class="ch-hb-row" style="--i:${i};--r:${i + 1}"><div class="ch-hb-lab">${esc(r.label)}</div><div class="ch-hb-track">${mark}</div><div class="ch-hb-val">${r.hi == null ? `<b>${esc(f3(r.value))}</b>` : `<b>${esc(f3(r.lo))}</b> – <b>${esc(f3(r.value))}</b> – <b>${esc(f3(r.hi))}</b>`}${r.note ? `<span class="ch-hb-note">${esc(r.note)}</span>` : ''}</div></div>`;
    }).join('');
    return `<figure class="ch-plot ch-hbars" data-reveal role="group" aria-label="${esc(label)}"><div class="ch-hb-body"><div class="ch-hb-grid" style="grid-row:1 / span ${Math.max(1, rows.length)}" aria-hidden="true">${grid}</div>${body}<div class="ch-hb-axis" style="grid-row:${rows.length + 1}" aria-hidden="true">${axis}</div></div></figure>`;
  }

  function storyChapters(rk, inSet, scoped) {
    const rows = ROWS.filter(r => !inSet || inSet.has(r.w));
    const byTask = new Map();
    for (const r of rows) { if (!byTask.has(r.t)) byTask.set(r.t, []); byTask.get(r.t).push(r); }
    const tasks = [...byTask.entries()].map(([t, rs]) => ({ t, rs, papers: new Set(rs.map(r => r.w)).size }))
      .sort((a, b) => b.papers - a.papers || cmp(a.t, b.t));
    const chs = [], add = c => { c.n = chs.length + 1; chs.push(c); };
    for (const { t, rs, papers } of tasks) {
      const tables = rk.tables.filter(x => x.task === t).sort((a, b) => b.models - a.models);
      const bases = rk.baselines.filter(b => b.task === t).slice(0, 8);
      let title = 'No ranked table', lead;
      if (tables.length) {
        const T = tables[0], k = Math.min(6, T.top.length);
        title = tableName(T);
        lead = k >= 2
          ? `${tableName(T)}: ${CH.num(T.models)} models; the top ${CH.num(k)} lie within ${f3(T.top[0].v - T.top[k - 1].v)}.`
          : `${tableName(T)}: ${CH.num(T.models)} models; the best value is ${f3(T.top[0].v)}.`;
        if (tables.length > 1) lead += ` ${CH.num(tables.length - 1)} more ${tables.length === 2 ? 'table' : 'tables'} follow.`;
      } else {
        lead = `${CH.xofy(papers, null, 'papers')} report ${CH.num(rs.length)} result rows; no table has enough models${scoped ? ' in this scope' : ''}.`;
      }
      let body = '';
      for (const T of tables.slice(0, 3)) {
        body += `<div><p class="ch-sub">${esc(tableName(T))} · ${CH.num(T.models)} models${T.models > T.top.length ? `, top ${CH.num(T.top.length)} shown` : ''}</p>` +
          vbars(T.top.slice(0, 10).map(r => ({ label: r.m, value: r.v, tone: 'acc', note: `paper ${short(r.w)}`, tip: `${r.m}: ${f3(r.v)} on ${tableName(T)} (${TITLES[r.w] || r.w})` })), `Top models, ${tableName(T)}`) + '</div>';
      }
      if (bases.length) {
        body += `<div><p class="ch-sub">Re-reported baselines: lowest, median and highest value across papers</p>` +
          vbars(bases.map(b => ({ label: `${b.model} · ${b.dataset} · ${b.metric}`, lo: b.min, value: b.median, hi: b.max, tone: 'inc', text: `${f3(b.min)} to ${f3(b.max)}, median ${f3(b.median)}`,
            note: `${CH.num(b.papers)} papers`, tip: `${b.model} on ${b.dataset} (${b.metric}): ${CH.num(b.papers)} papers, ${f3(b.min)} to ${f3(b.max)}, median ${f3(b.median)}` })), `Spread of re-reported baselines, ${t}`) + '</div>';
      }
      const per = new Map();
      for (const r of rs) { const k = `${r.d[1]} · ${r.x[1]}`; if (!per.has(k)) per.set(k, new Set()); per.get(k).add(r.w); }
      const pr = [...per.entries()].map(([k, s]) => ({ label: k, value: s.size, of: papers, tone: 'acc' })).sort((a, b) => b.value - a.value || cmp(a.label, b.label)).slice(0, 8);
      body += `<div><p class="ch-sub">Papers reporting each dataset and metric</p>${CH.hbars(pr, { label: `Papers per dataset and metric, ${t}`, unit: 'papers' })}</div>`;
      add({ id: 't' + (chs.length + 1), kicker: cap(t), title, lead, count: `${CH.num(papers)} ${papers === 1 ? 'paper' : 'papers'}`,
        info: H.info(panel(`Result rows of the task “${t}”: the best models per table, the spread of baselines that other papers re-reported, and how many papers report each dataset and metric.`, (M.part_a || '') + ' ' + (M.part_b || '')), 'About this chapter'), body });
    }
    if (ROWS.length) {
      const merged = rows.filter(r => r.d[0] !== r.d[1] || r.s[0] !== r.s[1] || r.x[0] !== r.x[1]);
      const pairs = new Set(); merged.forEach(r => [r.d, r.s, r.x].forEach(p => { if (p[0] !== p[1]) pairs.add(JSON.stringify(p)); }));
      const nonPublic = rows.filter(r => r.ap !== 'public').length, skipped = (L.skipped && L.skipped.value) || 0, N = ROWS.length;
      const lead = `${CH.xofy(rows.length, N, 'result rows')} are in scope; ${CH.num(rk.hiddenBaseline)} baseline rows are hidden by the scope, and ${CH.num(merged.length)} rows had a vocabulary merge applied.`;
      const cr = [
        { label: 'Rows in scope', value: rows.length, of: N, tone: 'acc' },
        { label: 'Baseline rows hidden by the scope', value: rk.hiddenBaseline, of: N, tone: 'exc' },
        { label: 'Own-model rows outside the scope', value: rk.hiddenOwn, of: N, tone: 'exc' },
        { label: 'Rows on data that is not public', value: nonPublic, of: rows.length, tone: 'mut' },
        { label: 'Rows with a vocabulary merge applied', value: merged.length, of: rows.length, tone: 'inc' }];
      add({ id: 'comparability', kicker: 'Comparability', title: 'What the scope and the merges change', lead,
        count: `${CH.num(pairs.size)} spellings merged`,
        info: H.info(panel('How many rows the scope hides and how many spellings the approved vocabulary merged, so a table can be read for what it compares.', (M.scope || '') + ' ' + (M.vocabulary || '')), 'About comparability'),
        body: CH.hbars(cr, { label: 'Rows hidden and merged', unit: 'rows' }) +
          `<p class="ch-cap">${scoped ? 'The scope bar applies: only papers in scope are ranked.' : 'No scope is set: every paper is ranked.'}${skipped ? ` ${CH.num(skipped)} rows without a usable value were left out before this page.` : ''}</p>` });
    }
    return chs;
  }
  function mountStory(rk, inSet, scoped) {
    const chs = storyChapters(rk, inSet, scoped), el = document.getElementById('lbStory');
    if (!el) return;
    el.innerHTML = `<p class="meta">${CH.num(chs.length)} chapters, one per task, then comparability. Figures follow the scope bar.</p>` + CH.nav(chs.map(c => ({ id: c.id, n: c.n, label: c.kicker }))) + chs.map(CH.chapter).join('');
    storyView = CH.mount(el, { tip: H.tip });
  }

  function render() {
    if (storyView) { storyView.destroy(); storyView = null; }
    const { res, rk, scoped } = view();
    const tasks = [...new Set(rk.tables.map(t => t.task))], metrics = [...new Set(rk.tables.filter(t => !st.task || t.task === st.task).map(t => t.metric))];
    const tables = rk.tables.filter(t => (!st.task || t.task === st.task) && (!st.metric || t.metric === st.metric));
    const bases = rk.baselines.filter(b => (!st.task || b.task === st.task) && (!st.metric || b.metric === st.metric));
    const opt = (list, cur, all) => `<option value="">${all}</option>` + list.map(v => `<option value="${esc(v)}" ${v === cur ? 'selected' : ''}>${esc(v)}</option>`).join('');
    const nRows = ROWS.length;
    const lead = !L.miner ? 'No results miner is registered in this project.'
      : !nRows ? 'The results miner has no usable row yet.'
      : `${fmt(tables.length)} tables rank own models; ${fmt(bases.length)} baselines were reported by several papers.`;
    const vocab = Object.entries(VOC).map(([k, v]) => `${k}: ${v.approved ? 'merged through ' + v.key : 'no approved property, shown as extracted'}`).join(' · ');
    const hidden = scoped ? `<p class="lb-hidden" id="lbHidden" role="status">${fmt(rk.hiddenBaseline)} baseline rows hidden (source paper out of scope)${rk.hiddenOwn ? `; ${fmt(rk.hiddenOwn)} own-model rows outside the scope` : ''}.</p>` : '';
    const tabs = `<div class="lb-tabs"><div class="seg" role="group" aria-label="Leaderboard views" id="lbTabs">${TABS.map(t => `<button type="button" data-t="${t[0]}" aria-pressed="${t[0] === st.tab}">${t[1]}</button>`).join('')}</div></div>`;
    const body = !nRows ? `<div class="card lb-empty">No result rows to rank.</div>` : tabs + hidden + (st.tab === 'story' ? '<div class="lb-story" id="lbStory"></div>' : `
      <div class="lb-sel"><label class="meta">Task <select class="btn" id="lbTask" aria-label="Task">${opt(tasks, st.task, 'All tasks')}</select></label>
      <label class="meta">Metric <select class="btn" id="lbMetric" aria-label="Metric">${opt(metrics, st.metric, 'All metrics')}</select></label></div>
      <h2 class="h2">Own models ${H.info(panel('Per table, the best value of each own model and paper, public datasets only.', (M.part_a || '') + ' ' + (M.names || '')))}</h2>
      ${tables.length ? tables.map(t => tableCard(t)).join('') : `<div class="card lb-empty">${scoped ? 'No table has enough models in this scope.' : 'No table has enough models.'}</div>`}
      <h2 class="h2" style="margin-top:28px">Re-reported baselines ${H.info(panel('How often another paper reported the same baseline, and how far the numbers spread.', (M.part_b || '') + ' ' + (M.scope || '')))}</h2>
      ${bases.length ? `<section class="card lb-card"><div class="lb-tbl"><table class="t" id="lbBase"><thead><tr><th>Baseline</th><th>Data · setting · metric</th><th class="r">Papers</th><th class="r">Median</th><th class="r">Min</th><th class="r">Max</th></tr></thead><tbody>` +
        bases.map(b => `<tr><td>${esc(b.model)}</td><td>${esc(b.dataset)} · ${esc(b.setting)} · ${esc(b.metric)}</td><td class="r">${fmt(b.papers)}</td><td class="r">${num(b.median)}</td><td class="r">${num(b.min)}</td><td class="r">${num(b.max)}</td></tr>`).join('') +
        `</tbody></table></div></section>` : `<div class="card lb-empty">No baseline was reported by enough papers${scoped ? ' in this scope' : ''}.</div>`}`);
    main.innerHTML = H.header({ title: 'Leaderboard', sub: 'Reported results of the papers, ranked per table.', level: 1,
        infoHtml: panel('Result rows read from the papers by ' + (L.miner ? L.miner : 'a results miner') + ', ranked per dataset, setting and metric.', (M.source || '') + ' ' + (M.vocabulary || '') + ' ' + (M.access || '') + ' ' + (M.values || '')) }) +
      `<p class="lead" id="lbLead">${esc(lead)}</p><div id="lbLine"></div><p class="lb-vocab" id="lbVocab">${esc(vocab)}${L.skipped && L.skipped.value ? ' · ' + fmt(L.skipped.value) + ' rows without a usable value left out' : ''}</p>${body}`;
    if (SC) SC.renderLine(document.getElementById('lbLine'), res, {});
    if (nRows && st.tab === 'story') mountStory(rk, scoped ? new Set(res.inScope.map(w => w.id)) : null, scoped);
    wire();
  }
  function wire() {
    main.querySelectorAll('#lbTabs [data-t]').forEach(b => b.onclick = () => { st.tab = b.dataset.t; writeHash(); render(); });
    const t = document.getElementById('lbTask'), m = document.getElementById('lbMetric');
    if (t) t.onchange = () => { st.task = t.value; st.metric = ''; writeHash(); render(); };
    if (m) m.onchange = () => { st.metric = m.value; writeHash(); render(); };
    main.querySelectorAll('[data-ev]').forEach(b => b.onclick = () => { const k = b.dataset.ev; st.open.has(k) ? st.open.delete(k) : st.open.add(k); render(); });
    main.querySelectorAll('[data-open]').forEach(a => a.onclick = e => { e.preventDefault(); H.openDrawer(a.dataset.open); });
  }
  readHash(); render();
  if (SC) SC.onChange(render);
  window.addEventListener('hashchange', () => { readHash(); render(); });
  document.addEventListener('hub:theme', render);
});
