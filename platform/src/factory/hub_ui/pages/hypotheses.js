/* Hypotheses page. Payload: shell, hypotheses (services/hub_hypotheses.py). Every number comes from the payload.
   Sections: stage strip, how to run it, grounding, queue, leads by state, hypotheses, statistics.
   Acts (live hub only): /ui/act/lead-decide, /ui/act/hypothesis-register, /ui/act/hypothesis-abandon.
   Everything an agent proposed is labelled a proposal and is never evidence (R-87). Tabs: The story (default, chapters
   from the payload with the HUB_CH kit) and Details (the sections above). Hash: tab, state, rq; a hash with state or rq
   and no tab opens Details, as before the story tab existed. */
HUB.load(['shell', 'hypotheses']).then(d => {
  const H = HUB.init(d.shell);
  const D = d.hypotheses || {};
  const main = H.mount({ page: 'hypotheses', crumb: 'Hypotheses' });
  const { esc, fmt } = H;
  const M = D.methods || {};
  const ST = D.stages || [], G = D.grounding || { sources: [], skipped: [], miners: [], lineage: {}, total: 0 };
  const Q = D.queue || { items: [], leads_open: [], order_by: [], total_candidates: 0, shown: 0, cap: 0 };
  const L = D.leads || { by_state: {}, totals: {}, cap: 0 };
  const HY = D.hypotheses || { items: [], totals: {}, total: 0, cap: 0 };
  const S = D.stats || {};
  const RQ = D.rq || [];

  if (!document.getElementById('hy-style')) {
    const st = document.createElement('style'); st.id = 'hy-style';
    st.textContent = `
.hy-card{padding:18px 18px 14px;margin-top:var(--gap)}
.hy-strip{list-style:none;margin:18px 0 0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.hy-stage{background:var(--surface);border-radius:var(--r);padding:12px 14px;display:flex;flex-direction:column;gap:4px;min-height:132px}
.hy-stage .nm{font:500 var(--t-s) var(--f-ui);color:var(--fg)}
.hy-stage .n{font:500 var(--t-l) var(--f-mono);color:var(--fg)}
.hy-stage .u{font:400 var(--t-xs) var(--f-ui);color:var(--mut)}
.hy-stage .mk{font:500 var(--t-xs) var(--f-ui);color:var(--mut)}
.hy-stage.done .mk{color:var(--inc)}
.hy-stage.empty{box-shadow:inset 0 0 0 1px var(--hair)}
.hy-stage .miss{font:400 var(--t-xs) var(--f-ui);color:var(--mut)}
.hy-notice{margin:14px 0 0;padding:10px 14px;border-radius:var(--r);background:var(--raised);font:400 var(--t-s) var(--f-ui);color:var(--mut)}
.hy-tag{display:inline-block;font:500 var(--t-xs) var(--f-ui);padding:2px 7px;border-radius:999px;background:var(--raised);color:var(--mut);margin-right:6px;vertical-align:1px}
.hy-tag.prop{box-shadow:inset 0 0 0 1px var(--dim)}
.hy-list{list-style:none;margin:0;padding:0}
.hy-item{padding:14px 0;border-top:1px solid var(--hair)}
.hy-item:first-child{border-top:0}
.hy-item .tt{font:500 var(--t-m)/1.35 var(--f-ui);color:var(--fg);margin:0 0 6px;overflow-wrap:anywhere}
.hy-rank{font:500 var(--t-s) var(--f-mono);color:var(--mut);margin-right:8px}
.hy-why{font:400 var(--t-xs) var(--f-ui);color:var(--mut);margin:6px 0}
.hy-ev{margin:8px 0 0;padding:0 0 0 12px;border-left:2px solid var(--hair);font:400 var(--t-s)/1.45 var(--f-ui)}
.hy-ev q{color:var(--fg)}
.hy-ev .meta{display:block;margin-top:2px}
.hy-flags{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 0}
.hy-act{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
.hy-gates{display:flex;flex-wrap:wrap;gap:6px 12px;margin:8px 0 0;font:400 var(--t-xs) var(--f-ui);color:var(--mut)}
.hy-gates .pass{color:var(--inc)}.hy-gates .fail{color:var(--exc)}.hy-gates .pending{color:var(--dim)}
.hy-how ol{margin:8px 0 0 18px;padding:0;font:400 var(--t-m)/1.5 var(--f-ui)}
.hy-how li{margin:6px 0}
.hy-how code{font:400 var(--t-s) var(--f-mono);background:var(--raised);padding:1px 6px;border-radius:4px}
.hy-empty{color:var(--mut);font:400 var(--t-m)/1.5 var(--f-ui);padding:14px 4px}
.hy-sel{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 6px}
.hy-form{display:inline-flex;flex-wrap:wrap;gap:8px;align-items:center}
.hy-form select,.hy-form input{font:400 var(--t-s) var(--f-ui);background:var(--raised);color:var(--fg);border:0;border-radius:var(--r-s);padding:6px 8px}
.hy-kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px;margin:8px 0 0}
.hy-kv div{background:var(--raised);border-radius:var(--r-s);padding:8px 10px}
.hy-kv b{display:block;font:500 var(--t-m) var(--f-mono);color:var(--fg)}
.hy-kv span{font:400 var(--t-xs) var(--f-ui);color:var(--mut)}
.hy-tabs{margin:18px 0}
.hy-story .ch-sub{margin:14px 0 6px;font:500 var(--t-s) var(--f-ui);color:var(--fg)}
.hy-story .hy-ev{margin:0 0 10px}
.hy-story .hy-ev .who{font:500 var(--t-xs) var(--f-ui);color:var(--acc)}
.hy-dv-row{display:grid;grid-template-columns:minmax(7rem,16rem) minmax(0,1fr) minmax(7rem,auto);column-gap:12px;align-items:center;margin:0 0 9px}
.hy-dv-lab{font:400 var(--t-s)/1.3 var(--f-ui);color:var(--fg);overflow-wrap:anywhere}
.hy-dv-track{position:relative;height:16px}
.hy-dv-track::before{content:"";position:absolute;left:50%;top:-3px;bottom:-3px;border-left:1px solid var(--line)}
.hy-dv-track .l,.hy-dv-track .r{position:absolute;top:0;bottom:0;border-radius:3px;background:var(--c)}
.hy-dv-track .l{right:50%;transform-origin:100% 50%}
.hy-dv-track .r{left:50%}
.hy-dv-val{font:400 var(--t-xs)/1.3 var(--f-mono);color:var(--mut)}
.hy-dv-axis{display:flex;justify-content:space-between;font:400 var(--t-xs) var(--f-ui);color:var(--dim);margin:0 0 8px}
@media (max-width:700px){.hy-dv-row{grid-template-columns:1fr}}`;
    document.head.appendChild(st);
  }

  const panel = (what, how) => `<b>What it shows</b> ${esc(what)}${how ? `<p><span class=k>How it’s computed.</span> ${esc(how)}</p>` : ''}`;
  const sect = (title, info, body, extra) => `<section class="card hy-card">${H.header({ title, infoHtml: info })}${extra || ''}${body}</section>`;
  const empty = msg => `<div class="hy-empty">${esc(msg)}</div>`;
  const SRC = { 'technique-challenge': 'Technique challenge', 'technique-combination': 'Technique combination', 'technique-gap': 'Technique gap', 'claims-limitation': 'Limitation in the claims', technique: 'Technique rows', claims: 'Claims rows', 'other-miner': 'Another miner', rows: 'Extracted rows', none: 'No row', mixed: 'Mixed', lead: 'Lead' };
  const srcName = s => SRC[s] || H.pretty(s);
  const workLink = (id, title) => `<a href="corpus.html#id=${encodeURIComponent(id)}">${esc(title || id)}</a>`;
  const share = v => v == null ? 'none' : Math.round(100 * v) + '%';
  const prop = '<span class="hy-tag prop">Proposal</span>';
  const MARK = { pass: '✓ ', fail: '✗ ', pending: '… ', 'n/a': '– ' };
  const served = !!HUB.served;
  const disabledNote = 'Available in the live hub';

  const st = { state: 'open', rq: '', tab: 'story' };
  const STATES = ['open', 'promoted', 'parked', 'discarded'];
  const TABS = [['story', 'The story'], ['details', 'Details']];
  let storyView = null;
  const readHash = () => {
    const h = H.hash.get(), s = h.get('state'), q = h.get('rq'), t = h.get('tab');
    st.state = STATES.includes(s) ? s : 'open'; st.rq = RQ.some(g => g.id === q) ? q : '';
    st.tab = TABS.some(x => x[0] === t) ? t : (s || q) ? 'details' : 'story';
  };
  const inRq = x => !st.rq || (x.serves_rq || 'default') === st.rq;
  const rqTag = x => `<span class="hy-tag" title="The research question it serves">${x.serves_rq ? esc(x.serves_rq) : 'RQ4, RQ5 (default)'}</span>`;
  function rqChips() {
    if (RQ.length < 2) return '';
    return '<div class="hy-sel" role="group" aria-label="Research question"><button type="button" class="chip" data-rq="" aria-pressed="' + (st.rq === '') + '">All</button>' + RQ.map(g => `<button type="button" class="chip" data-rq="${esc(g.id)}" aria-pressed="${st.rq === g.id}">${esc(g.label)} <span class="n">${fmt(g.leads + g.hypotheses)}</span></button>`).join('') + '</div>';
  }

  /* ---------- acts: one inline form per item; the service decides and may refuse ---------- */
  function ask(host, path, base, opts) {
    const { label, fields } = opts;
    const extra = document.createElement('span'); extra.className = 'hy-form';
    const inputs = {};
    (fields || []).forEach(f => {
      let el;
      if (f.options) {
        el = document.createElement('select'); el.setAttribute('aria-label', f.label);
        el.innerHTML = `<option value="">${esc(f.label)}</option>` + f.options.map(o => `<option value="${esc(o)}">${esc(H.pretty(o))}</option>`).join('');
      } else { el = document.createElement('input'); el.type = 'text'; el.maxLength = 300; el.placeholder = f.label; el.setAttribute('aria-label', f.label); }
      inputs[f.key] = el; extra.appendChild(el);
    });
    HUB.confirm(host, label, () => {
      const body = Object.assign({}, base);
      for (const [k, el] of Object.entries(inputs)) if (el.value.trim()) body[k] = el.value.trim();
      return HUB.post(path, body).then(r => {
        host.textContent = r.ok ? 'Recorded. The page shows it after the next rebuild.' : 'Refused: ' + r.message;
      });
    }, extra);
  }
  function leadButtons(lead) {
    if (!served) return `<div class="hy-act"><button type="button" class="btn" disabled title="${disabledNote}">Decide</button><span class="meta">${disabledNote}</span></div>`;
    const btn = (k, l) => `<button type="button" class="btn" data-decide="${k}" data-lead="${esc(lead.lead_id)}">${l}</button>`;
    return `<div class="hy-act">${btn('promote', 'Promote')}${btn('park', 'Park')}${btn('discard', 'Discard')}<span data-host="${esc(lead.lead_id)}" aria-live="polite"></span></div>`;
  }
  function hypButtons(h) {
    if (!served) return '';
    const closed = ['abandoned', 'superseded', 'evaluated'].includes(h.state);
    const reg = ['draft', 'reviewed'].includes(h.state) ? `<button type="button" class="btn" data-register="${esc(h.hypothesis_id)}">Register</button>` : '';
    const ab = closed ? '' : `<button type="button" class="btn" data-abandon="${esc(h.hypothesis_id)}">Abandon</button>`;
    return reg || ab ? `<div class="hy-act">${reg}${ab}<span data-host="${esc(h.hypothesis_id)}" aria-live="polite"></span></div>` : '';
  }

  /* ---------- sections ---------- */
  function strip() {
    const mark = s => s.state === 'done' ? '● Has content' : s.state === 'session' ? '◐ In the session' : '○ Nothing yet';
    return '<ol class="hy-strip" aria-label="Engine stages">' + ST.map(s => {
      const n = s.count == null ? '' : `<span class="n">${fmt(s.count)}</span><span class="u">${esc(s.unit)}</span>`;
      const miss = s.state === 'empty' && s.missing ? `<span class="miss">Missing: ${esc(s.missing)}</span>` : '';
      return `<li class="hy-stage ${esc(s.state)}"><span class="nm">${esc(s.label)} ${H.info(esc(s.made_by), 'What makes ' + s.label)}</span>${n}<span class="mk">${mark(s)}</span>${miss}</li>`;
    }).join('') + '</ol>';
  }

  function howTo() {
    return sect('How to run it', panel('How the engine is started. The platform computes and records; a Claude session supplies the judgement.', ''),
      `<div class="hy-how"><p>Start a Claude Code session in this project and run the skill <code>${esc(D.skill || 'rf-hypothesis-engine')}</code>. Use a session that has not run a screening, extraction or mining pass.</p><ol>` +
      '<li>The skill first asks for its settings: the sources to draw from, how many candidates, the critic and the ordering measure. Say what you want or accept the defaults it states.</li>' +
      '<li>It proposes observations and leads and records them. They appear here as proposals within moments of the next rebuild.</li>' +
      '<li>You decide each lead on this page (promote, park or discard). A hypothesis is drafted only from a promoted lead, then a fresh session reviews it.</li>' +
      '<li>You register or abandon a reviewed hypothesis. The session never does.</li></ol></div>');
  }

  function grounding() {
    const rows = G.sources.length ? '<div class="hy-kv">' + G.sources.map(s => `<div><b>${fmt(s.total)}</b><span>${esc(srcName(s.id))}</span></div>`).join('') + '</div>' : '';
    const lin = G.lineage || {};
    const lineage = `<div class="hy-kv"><div><b>${fmt(lin.relations || 0)}</b><span>Relations between works</span></div><div><b>${fmt(lin.ideas || 0)}</b><span>Ideas in the lineage</span></div></div>`;
    const miners = G.miners.length ? `<p class="meta">Read from ${esc(G.miners.join(', '))}. Exploratory rows, not evidence.</p>` : '';
    const skipped = G.skipped.length ? `<p class="meta">${G.skipped.map(s => esc(s.id + ': ' + s.reason)).join('; ')}</p>` : '';
    const missing = G.missing ? `<div class="hy-empty">Missing: ${esc(G.missing)}. The technique and claims miners produce the rows the engine reads.</div>` : '';
    const absent = G.absence_only_works ? `<p class="meta">${fmt(G.absence_only_works)} works state no limitation and give no observation.</p>` : '';
    return sect('Grounding', panel('What the engine can draw observations from, and what the project holds in lineage.', M.grounding), missing + rows + miners + skipped + absent + '<p class="meta">Lineage</p>' + lineage);
  }

  function evidence(e) {
    const q = (e.quotes || []).map(x => x.quote ? `<div class="hy-ev"><q>${esc(x.quote)}</q><span class="meta">${esc(H.pretty(x.role))}${x.anchor ? ' · ' + esc(x.anchor) : ''} · ${workLink(x.work_id, x.work_id)}</span></div>` : `<div class="hy-ev"><span class="meta">${esc(H.pretty(x.role))}: no stored quote · ${workLink(x.work_id, x.work_id)}</span></div>`).join('');
    const more = e.quotes_total > (e.quotes || []).length ? `<p class="meta">${fmt(e.quotes_total - e.quotes.length)} more quotes behind it.</p>` : '';
    const works = (e.works || []).length ? `<p class="meta">Works: ${e.works.map(w => workLink(w.work_id, w.title)).join(' · ')}${e.works_total > e.works.length ? ` and ${fmt(e.works_total - e.works.length)} more` : ''}</p>` : '';
    return q + more + works;
  }
  function prior(e) {
    if (!e.prior_total) return '';
    return `<p class="meta">Shares rows with: ${e.prior.map(p => esc(p.kind + ' ' + p.id)).join(', ')}${e.prior_total > e.prior.length ? ` and ${fmt(e.prior_total - e.prior.length)} more` : ''}</p>`;
  }
  function entry(e) {
    const flags = (e.flags || []).length ? `<div class="hy-flags">${e.flags.map(f => `<span class="hy-tag">${esc(H.pretty(f))}</span>`).join('')}</div>` : '';
    const rec = e.recorded_as ? `<p class="meta">Already recorded as lead ${esc(e.recorded_as.lead_id)} (${esc(e.recorded_as.state)}).</p>` : '';
    const title = e.kind === 'candidate' ? e.observation : 'Open lead ' + e.entry_id;
    return `<li class="hy-item"><p class="tt"><span class="hy-rank">${fmt(e.rank)}</span>${prop}<span class="hy-tag">${esc(srcName(e.source))}</span> ${esc(title)}</p>` +
      `<div class="hy-why">Why here: ${(e.why || []).map(esc).join(' · ')}</div>` + evidence(e) + prior(e) + rec + flags + '</li>';
  }
  function queue() {
    const rule = `<p class="meta">${esc(Q.order_rule || '')}</p>`;
    if (!Q.items.length) return sect('Lead queue', panel('The observations and open leads, ordered by computed measures.', M.queue), empty('No observation is queued. The engine reads the technique and claims rows of the core layer; see Grounding for what is missing.'));
    const note = `<p class="meta">${fmt(Q.shown)} of ${fmt(Q.total_candidates)} observations shown. An observation becomes a lead only when a session records it. ${esc(Q.comparability || '')}</p>`;
    return sect('Lead queue', panel('Observations from the corpus, each with the evidence behind it, ordered by the printed rule.', M.queue), `<ol class="hy-list">${Q.items.map(entry).join('')}</ol>`, rule + note);
  }

  function leadItem(l) {
    const kinds = Object.entries(l.trigger_kinds || {}).map(([k, v]) => `${fmt(v)} ${esc(k)}`).join(', ');
    const dec = l.decision ? `<p class="meta">Your decision: ${esc(l.decision)}${l.reason ? ' (' + esc(H.pretty(l.reason)) + ')' : ''}${l.note ? ' · ' + esc(l.note) : ''}</p>` : '';
    const ev = l.entry ? `<div class="hy-why">Why here: ${(l.entry.why || []).map(esc).join(' · ')}</div>` : '';
    const works = (l.works || []).length ? `<p class="meta">Works: ${l.works.map(w => workLink(w, w)).join(' · ')}</p>` : '';
    const priorTxt = l.prior_total ? `<p class="meta">Shares rows with ${fmt(l.prior_total)} earlier lead, hypothesis or closed direction.</p>` : '';
    const canDecide = l.state === 'open' || l.state === 'parked';
    return `<li class="hy-item"><p class="tt">${prop}<span class="hy-tag">${esc(l.state)}</span>${rqTag(l)} ${esc(l.text)}</p><p class="meta">Cites ${kinds || 'nothing'}${l.framework ? ' · framework ' + esc(l.framework) : ''}</p>` + ev + works + priorTxt + dec + (canDecide ? leadButtons(l) : '') + '</li>';
  }
  function leads() {
    const chips = '<div class="hy-sel" role="group" aria-label="Lead state">' + STATES.map(s => `<button type="button" class="chip" data-state="${s}" aria-pressed="${st.state === s}">${esc(H.pretty(s))} <span class="n">${fmt((L.totals || {})[s] || 0)}</span></button>`).join('') + '</div>';
    const total = Object.values(L.totals || {}).reduce((a, b) => a + b, 0);
    if (!total) return sect('Leads', panel('Leads by state: proposals you promote, park or discard.', M.leads), empty('No lead is recorded yet. A lead is a short note a session writes from an observation, citing rows that resolve. Run the skill below to produce some.'));
    const list = ((L.by_state || {})[st.state] || []).filter(inRq);
    const shown = list.length, tot = (L.totals || {})[st.state] || 0;
    const body = list.length ? `<ol class="hy-list">${list.map(leadItem).join('')}</ol>` + (tot > shown ? `<p class="meta">${fmt(shown)} of ${fmt(tot)} shown, newest first.</p>` : '') : empty('No lead in this state.');
    return sect('Leads', panel('Leads by state. Every lead is a proposal; only you decide it.', M.leads), body, chips);
  }

  function hypItem(h) {
    const gates = (h.gates || []).map(g => `<span class="${esc(g.status)}" title="${esc(g.detail || '')}">${MARK[g.status] || ''}${esc(g.label)}${g.detail ? ' (' + esc(g.detail) + ')' : ''}</span>`).join('');
    const rv = h.last_review ? `<p class="meta">Latest independent review: ${esc(h.last_review.recommend)}${h.last_review.failed.length ? ' · failed ' + esc(h.last_review.failed.join(', ')) : ''}${h.last_review.critic_model ? ' · model ' + esc(h.last_review.critic_model) : ''}. ${fmt(h.reviews)} counted${h.reviews_ignored ? `, ${fmt(h.reviews_ignored)} not counted` : ''}.</p>` : '';
    const dis = h.abandon_reason ? `<p class="meta">Abandoned: ${esc(H.pretty(h.abandon_reason))}</p>` : '';
    const con = h.conclusion ? `<p class="meta">Your conclusion (interpretation): ${esc(h.conclusion)}</p>` : '';
    const flags = (h.flags || []).length ? `<div class="hy-flags">${h.flags.map(f => `<span class="hy-tag">${esc(H.pretty(f))}</span>`).join('')}</div>` : '';
    return `<li class="hy-item"><p class="tt">${prop}<span class="hy-tag">${esc(h.state)}</span><span class="hy-tag">${esc(h.kind)}</span>${rqTag(h)} ${esc(h.statement)}</p>` +
      `<p class="meta">${esc(h.treatment)} against ${esc(h.baseline)} on ${esc(h.metric)} · version ${esc(h.h_version)}${h.lead ? ' · from lead ' + esc(h.lead) : ''}</p>` +
      `<p class="hy-why">Falsifier: ${esc(h.falsifier)}</p><div class="hy-gates" aria-label="Gates">${gates}</div>` + rv + dis + con + flags + hypButtons(h) + '</li>';
  }
  function hypotheses() {
    if (!HY.total) return sect('Hypotheses', panel('Hypotheses drafted from promoted leads, with their gates and reviews.', M.hypotheses), empty('No hypothesis is drafted yet. A draft starts from a promoted lead; a fresh session then reviews it, and you register or abandon it.'));
    const tot = Object.entries(HY.totals || {}).filter(([, v]) => v).map(([k, v]) => `${fmt(v)} ${esc(k)}`).join(' · ');
    const more = HY.total > HY.items.length ? `<p class="meta">${fmt(HY.items.length)} of ${fmt(HY.total)} shown, newest first.</p>` : '';
    return sect('Hypotheses', panel('Hypotheses with their state, gates and review. A hypothesis is a proposal, not a finding.', M.hypotheses), `<ol class="hy-list">${HY.items.filter(inRq).map(hypItem).join('')}</ol>${more}`, `<p class="meta">${tot}</p>`);
  }

  function stats() {
    if (S.recorded == null) return '';
    const kv = (v, l) => `<div><b>${v}</b><span>${esc(l)}</span></div>`;
    const rate = (a, b) => a == null ? 'none' : Math.round(100 * a) + '%';
    const by = o => Object.entries(o || {}).filter(([, v]) => v).map(([k, v]) => `${esc(H.pretty(k))} ${fmt(v)}`).join(' · ') || 'none';
    const src = Object.entries(S.by_source || {}).map(([k, v]) => `${esc(srcName(k))}: ${by(v)}`).join('; ');
    return sect('Statistics', panel('Counts of recorded leads, hypotheses and reviews.', M.stats),
      `<div class="hy-kv">${kv(fmt(S.recorded), 'Leads recorded')}${kv(fmt(S.decided), 'Leads decided')}${kv(rate(S.decided_promotion_rate), 'Promoted of decided')}${kv(fmt(S.hypotheses_drafted), 'Hypotheses drafted')}${kv(fmt(S.hypotheses_registered), 'Registered')}${kv(fmt(S.reviews), 'Reviews')}</div>` +
      `<p class="meta">Discard reasons: ${by(S.discard_reasons)}. Review recommendations: ${by(S.reviews_by_recommendation)}. Outcomes: ${by(S.outcomes)}.${src ? ' By source: ' + src + '.' : ''}</p>` +
      '<p class="meta">A promotion share describes how the engine is used, not how good its leads are.</p>');
  }

  /* ---------- The story: chapters from the payload (HUB_CH kit); a chapter without data is left out ---------- */
  /* Dates and actors: a lead carries `recorded` and `decided` ({at, by, kind}); a hypothesis `drafted`, `registered`,
     `abandoned`, `concluded` and `review_dates`; a review `at`/`by`. An older payload has none of them and the
     chapters that need them are left out. Missing from the payload (not added here): evidence for and against counted
     per hypothesis (only the share of supportive technique rows of a queue entry or lead exists), the researcher's
     ratings, a written balance on a hypothesis beyond its conclusion, and the experiments linked to a hypothesis. */
  const dayOf = at => (at && at.at ? String(at.at) : String(at || '')).slice(0, 10);
  const storyDraw = {};
  const SLAB = { draft: 'Drafted', reviewed: 'Reviewed', registered: 'Registered', evaluated: 'Evaluated', abandoned: 'Abandoned', superseded: 'Superseded' };
  const STONE = { draft: 'mut', reviewed: 'acc', registered: 'inc', evaluated: 'inc', abandoned: 'exc', superseded: 'dim' };
  const RTONE = { register: 'inc', revise: 'acc', reject: 'exc' };
  const OTONE = { supported: 'inc', refuted: 'exc' };
  const clip = (t, n) => { t = String(t || ''); return t.length > n ? t.slice(0, n).replace(/\s+\S*$/, '') + '…' : t; };
  function diverging(rows, label) {
    const CH = window.HUB_CH;
    return '<figure class="ch-plot" data-reveal role="group" aria-label="' + esc(label) + '"><div class="hy-dv-axis" aria-hidden="true"><span>← not supportive</span><span>0</span><span>supportive →</span></div>' + rows.map(r => {
      const aria = r.label + ': ' + r.text;
      const bar = (cls, v, tn) => v > 0 ? '<span class="' + cls + ' ch-mark ch-grow" style="width:' + (CH.clampPct(v, 100) / 2) + '%;--c:' + CH.tone(tn) + '" tabindex="0" role="img" aria-label="' + esc(aria) + '" data-tip="' + esc(aria) + '"></span>' : '';
      return '<div class="hy-dv-row"><div class="hy-dv-lab">' + esc(r.label) + '</div><div class="hy-dv-track">' + bar('l', r.neg, 'exc') + bar('r', r.pos, 'inc') + '</div><div class="hy-dv-val">' + esc(r.text) + '</div></div>';
    }).join('') + '</figure>';
  }
  function storyChapters() {
    const CH = window.HUB_CH, num = CH.num, xofy = CH.xofy;
    const chs = [], add = c => { c.n = chs.length + 1; chs.push(c); };
    const plural = (n, a, b) => num(n) + ' ' + (n === 1 ? a : b);
    const inf = t => t ? H.info(t, 'About this chapter') : '';
    const T = HY.totals || {}, total = HY.total || 0;
    const hyps = HY.items || [];
    const leadText = {};
    Object.values(L.by_state || {}).forEach(a => (a || []).forEach(l => { leadText[l.lead_id] = l.text; }));

    /* how many hypotheses, by state */
    if (total) {
      const order = Object.keys(SLAB).filter(k => k in T);
      const nz = order.filter(k => T[k]);
      add({ id: 'status', kicker: 'How many', title: 'Hypotheses by state',
        lead: plural(total, 'hypothesis is', 'hypotheses are') + ' recorded: ' + nz.map(k => num(T[k]) + ' ' + SLAB[k].toLowerCase()).join(', ') + '. Whole-pass figures: no scope applies here.',
        count: xofy(T.registered || 0, total, 'registered'), info: inf(M.hypotheses),
        body: CH.hbars(order.map(k => ({ label: SLAB[k], value: T[k] || 0, of: total, tone: STONE[k] || 'mut' })), { label: 'Hypotheses by state', max: total }) +
          '<p class="ch-cap">A hypothesis is in one state at a time. Each is a proposal until you register it; none is a finding.</p>' });
    }

    /* the researcher's decisions and written balance */
    const decided = S.decided || 0, byS = S.by_state || {};
    const noted = ['promoted', 'parked', 'discarded'].flatMap(k => ((L.by_state || {})[k] || []).filter(l => l.note || l.reason).map(l => ({ l, k })));
    const hypNotes = hyps.filter(h => h.conclusion || h.abandon_reason);
    if (decided || noted.length || hypNotes.length) {
      const rows = ['promoted', 'parked', 'discarded'].filter(k => k in byS).map(k => ({ label: H.pretty(k), value: byS[k] || 0, of: decided, tone: k === 'promoted' ? 'inc' : k === 'discarded' ? 'exc' : 'mut' }));
      const dr = Object.entries(S.discard_reasons || {}).filter(([, v]) => v).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
      const nDisc = byS.discarded || 0;
      const decStamps = ['promoted', 'parked', 'discarded'].flatMap(k => ((L.by_state || {})[k] || []).map(l => l.decided).filter(x => x && x.by));
      const humanDec = decStamps.filter(x => x.kind === 'human').length;
      const whoMeta = l => l.decided && l.decided.by ? ' · ' + esc(l.decided.by) + (l.decided.kind && l.decided.kind !== 'human' ? ' (' + esc(l.decided.kind) + ')' : '') + ', ' + esc(dayOf(l.decided)) : '';
      const lines = noted.slice(0, 10).map(({ l, k }) => '<div class="hy-ev"><span class="who">' + (l.decided && l.decided.kind && l.decided.kind !== 'human' ? 'An agent ' : 'You ') + esc(k === 'promoted' ? 'promoted' : k === 'parked' ? 'parked' : 'discarded') + (l.reason ? ' · ' + esc(H.pretty(l.reason)) : '') + '</span> ' + esc(clip(l.text, 120)) + (l.decided ? '<span class="meta">' + whoMeta(l).slice(3) + '</span>' : '') + (l.note ? '<span class="meta"><q>' + esc(l.note) + '</q></span>' : '') + '</div>')
        .concat(hypNotes.slice(0, 10).map(h => '<div class="hy-ev"><span class="who">Your ' + (h.conclusion ? 'conclusion' : 'reason for abandoning') + ' · ' + esc(SLAB[h.state] || h.state) + '</span> ' + esc(clip(h.statement, 120)) + '<span class="meta"><q>' + esc(h.conclusion || H.pretty(h.abandon_reason)) + '</q></span></div>')).join('');
      add({ id: 'balance', kicker: 'Your word', title: 'What you decided and wrote',
        lead: decided ? xofy(byS.promoted || 0, decided, 'decided leads were promoted') + '. Agents only propose; every decision here is yours.' : 'No lead is decided yet; the notes below are yours.',
        count: xofy(decided, S.recorded || 0, 'leads decided'), info: inf(M.leads),
        body: (decStamps.length ? '<p class="ch-cap">' + num(humanDec) + ' of ' + num(decStamps.length) + ' decisions are by a human; the actor is the one recorded with each decision.</p>' : '') +
          (rows.length && decided ? '<p class="ch-sub">Decisions on leads</p>' + CH.hbars(rows, { label: 'Decided leads by decision', max: decided }) : '') +
          (dr.length ? '<p class="ch-sub">Why leads were discarded</p>' + CH.hbars(dr.map(([k, v]) => ({ label: H.pretty(k), value: v, of: nDisc, tone: 'exc' })), { label: 'Discard reasons', max: nDisc }) : '') +
          (lines ? '<p class="ch-sub">In your words</p><div class="ch-plot" data-reveal>' + lines + '</div>' + (noted.length > 10 || hypNotes.length > 10 ? '<p class="ch-cap">The first ten of each are shown; the Details tab lists the rest.</p>' : '') : '<p class="ch-cap">No note or conclusion is written yet.</p>') });
    }

    /* evidence for and against, per queue entry or open lead */
    const seen = new Set(), ents = [];
    [...(Q.items || []), ...(Q.leads_open || [])].forEach(e => { if (e && !seen.has(e.entry_id)) { seen.add(e.entry_id); ents.push(e); } });
    const withShare = ents.filter(e => e.measures && typeof e.measures.supportive_share === 'number');
    if (withShare.length) {
      const rows = withShare.slice(0, 12).map(e => {
        const sh = e.measures.supportive_share, sup = e.measures.support;
        const pos = Math.round(100 * sh), neg = 100 - pos;
        const title = e.kind === 'candidate' ? e.observation : (leadText[e.entry_id] || 'Open lead ' + e.entry_id);
        return { label: clip(title, 70), neg, pos, text: pos + '% supportive · ' + plural(sup, 'work', 'works') };
      });
      const nulls = ents.length - withShare.length;
      add({ id: 'evidence', kicker: 'For and against', title: 'Evidence behind the candidates',
        lead: plural(withShare.length, 'candidate or open lead has', 'candidates and open leads have') + ' a supportive share: the share of its cited technique rows with supportive evidence, drawn each way from zero.',
        count: xofy(withShare.length, ents.length, 'entries drawn'), info: inf('Shares, not counts: the payload gives the share of cited technique rows that are supportive and the number of works behind an entry. A tally of evidence for and against per hypothesis is not in the payload. Not supportive covers every other evidence level, not only a contradiction.'),
        body: diverging(rows, 'Supportive and not supportive share per entry') +
          (nulls ? '<p class="ch-cap">' + xofy(nulls, ents.length, 'entries have no supportive share and are not drawn') + '.</p>' : '') +
          (withShare.length > 12 ? '<p class="ch-cap">The first 12 in queue order; the Details tab lists the rest.</p>' : '') });
    }

    /* independent reviews and their verdicts */
    const reviewed = hyps.filter(h => h.last_review);
    const nRev = S.reviews || 0;
    if (nRev || reviewed.length) {
      const rec = Object.entries(S.reviews_by_recommendation || {}).filter(([, v]) => v).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
      const unrev = hyps.filter(h => !h.last_review && !['abandoned', 'superseded'].includes(h.state)).length;
      add({ id: 'reviews', kicker: 'Reviews', title: 'Independent reviews and their verdicts',
        lead: plural(nRev, 'independent review is', 'independent reviews are') + ' recorded' + (rec.length ? ': ' + rec.map(([k, v]) => num(v) + ' ' + k).join(', ') : '') + '. A review recommends; you decide.',
        count: plural(reviewed.length, 'hypothesis reviewed', 'hypotheses reviewed') , info: inf(M.hypotheses),
        body: (rec.length ? CH.hbars(rec.map(([k, v]) => ({ label: H.pretty(k), value: v, of: nRev, tone: RTONE[k] || 'mut' })), { label: 'Reviews by recommendation', max: nRev }) : '') +
          (reviewed.length ? '<p class="ch-sub">Latest counted review per hypothesis</p><div class="ch-plot" data-reveal>' + reviewed.map(h => '<div class="hy-ev"><span class="who">' + esc(h.last_review.recommend) + '</span> ' + esc(clip(h.statement, 120)) + '<span class="meta">' + esc(SLAB[h.state] || h.state) + (h.last_review.failed && h.last_review.failed.length ? ' · failed ' + esc(h.last_review.failed.join(', ')) : ' · no item failed') + (h.last_review.critic_model ? ' · model ' + esc(h.last_review.critic_model) : '') + '</span></div>').join('') + '</div>' : '') +
          (unrev ? '<p class="ch-cap">' + xofy(unrev, hyps.length, 'of the hypotheses shown have no counted review') + '.</p>' : '') });
    }

    /* what testing found */
    const oc = Object.entries(S.outcomes || {}).filter(([, v]) => v).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
    if (oc.length) {
      const nOut = oc.reduce((a, [, v]) => a + v, 0);
      add({ id: 'outcomes', kicker: 'Tested', title: 'What testing found',
        lead: plural(nOut, 'hypothesis has', 'hypotheses have') + ' a recorded test outcome: ' + oc.map(([k, v]) => num(v) + ' ' + H.pretty(k).toLowerCase()).join(', ') + '.',
        count: xofy(nOut, total, 'tested'), info: inf(M.stats),
        body: CH.hbars(oc.map(([k, v]) => ({ label: H.pretty(k), value: v, of: nOut, tone: OTONE[k] || 'mut' })), { label: 'Outcomes of the latest evaluation', max: nOut }) +
          '<p class="ch-cap">Outcomes are the latest evaluation of each hypothesis. The experiment behind one is not linked in this payload.</p>' });
    }

    /* over time: hypotheses drafted, registered, concluded, abandoned; reviews; leads recorded and decided */
    const hd = k => hyps.map(h => dayOf(h[k])).filter(Boolean);
    const revDays = hyps.flatMap(h => (h.review_dates || []).map(dayOf)).filter(Boolean);
    const leadAll = Object.values(L.by_state || {}).flatMap(a => a || []);
    const ld = k => leadAll.map(l => dayOf(l[k])).filter(Boolean);
    const hSeries = [['Drafted', 'mut', hd('drafted')], ['Registered', 'inc', hd('registered')], ['Concluded', 'acc', hd('concluded')], ['Abandoned', 'exc', hd('abandoned')], ['Reviews', 'dim', revDays]].filter(x => x[2].length);
    const lSeries = [['Leads recorded', 'mut', ld('recorded')], ['Leads decided', 'inc', ld('decided')]].filter(x => x[2].length);
    const allDays = [...new Set([...hSeries, ...lSeries].flatMap(x => x[2]))].sort();
    if (allDays.length) {
      const month = allDays.length > 31;
      const keyOf = d => month ? d.slice(0, 7) : d;
      const keys = [...new Set(allDays.map(keyOf))];
      const mk = (ser, label) => w => CH.columns({ width: w, label, unit: '', cats: keys.map(x => ({ label: x.slice(month ? 2 : 5), long: x })), series: ser.map(x => ({ key: x[0], label: x[0], tone: x[1], values: keys.map(k => x[2].filter(d => keyOf(d) === k).length) })) });
      const per = month ? 'month' : 'day';
      const legend = ser => CH.legend(ser.map(x => ({ label: x[0], tone: x[1], n: x[2].length })));
      const drafted = hd('drafted').length;
      if (hSeries.length) storyDraw.time = mk(hSeries, 'Hypotheses and reviews per ' + per);
      if (lSeries.length) storyDraw.timeleads = mk(lSeries, 'Leads recorded and decided per ' + per);
      add({ id: 'time', kicker: 'Over time', title: 'When things happened',
        lead: [drafted ? plural(drafted, 'hypothesis', 'hypotheses') + ' drafted' : '', hd('registered').length ? num(hd('registered').length) + ' registered' : '', hd('concluded').length ? num(hd('concluded').length) + ' concluded' : '', revDays.length ? plural(revDays.length, 'dated review', 'dated reviews') : '', ld('recorded').length ? plural(ld('recorded').length, 'lead', 'leads') + ' recorded' : '', ld('decided').length ? num(ld('decided').length) + ' decided' : ''].filter(Boolean).join(', ') + ', between ' + allDays[0] + ' and ' + allDays[allDays.length - 1] + '.',
        count: plural(allDays.length, 'day with activity', 'days with activity'), info: inf('Each count is dated by the time of the event that recorded it: the draft, the registration, the conclusion, the abandonment, each review, each lead and its decision. A hypothesis or lead with no recorded time is left out of its column. A review counts here whether or not it is the latest one.'),
        body: (hSeries.length ? '<p class="ch-sub">Hypotheses and reviews</p>' + CH.slot('time', 'Hypotheses and reviews over time') + legend(hSeries) : '') +
          (lSeries.length ? '<p class="ch-sub">Leads</p>' + CH.slot('timeleads', 'Leads over time') + legend(lSeries) : '') });
    }

    /* the engine: observations, leads, the queue */
    const stages = ST.filter(x => x.count != null);
    if ((Q.total_candidates || S.recorded) && stages.length) {
      const sByState = ['open', 'promoted', 'parked', 'discarded'].filter(k => k in byS);
      add({ id: 'engine', kicker: 'Leads and queue', title: 'From observations to hypotheses',
        lead: plural(Q.total_candidates || 0, 'observation is', 'observations are') + ' queued, ' + num(Q.shown || 0) + ' shown; ' + plural(S.recorded || 0, 'lead is', 'leads are') + ' recorded and ' + plural(S.hypotheses_drafted || 0, 'hypothesis', 'hypotheses') + ' drafted.',
        count: xofy(Q.shown || 0, Q.total_candidates || 0, 'shown'), info: inf(M.stages),
        body: '<p class="ch-sub">Stage by stage</p>' + CH.hbars(stages.map(x => ({ label: x.label + ' (' + x.unit + ')', value: x.count, tone: 'acc' })), { label: 'Counts per stage of the engine' }) +
          (sByState.length && S.recorded ? '<p class="ch-sub">Leads by state</p>' + CH.hbars(sByState.map(k => ({ label: H.pretty(k), value: byS[k] || 0, of: S.recorded, tone: k === 'promoted' ? 'inc' : k === 'discarded' ? 'exc' : k === 'open' ? 'acc' : 'mut' })), { label: 'Leads by state', max: S.recorded }) : '') +
          '<p class="ch-cap">' + esc(Q.order_rule || '') + ' Observations and leads written by an agent are proposals.</p>' });
    }
    return chs;
  }
  function mountStory() {
    const root = main.querySelector('#hy-story');
    if (!root) return;
    const CH = window.HUB_CH;
    const chs = storyChapters();
    if (!chs.length) { root.innerHTML = '<p class="meta">No observation, lead, hypothesis or review is recorded yet, so there is no story to tell. The tools <code>lead_candidates</code> and <code>lead_record</code> fill the queue and the leads; <code>hypothesis_draft</code>, <code>hypothesis_review</code> and <code>hypothesis_register</code> fill the hypotheses and their reviews. They run under the skill <code>' + esc(D.skill || 'rf-hypothesis-engine') + '</code>; the Details tab says how to start it.</p>'; return; }
    root.innerHTML = '<p class="meta">' + CH.num(chs.length) + ' chapters, from how many hypotheses there are to how the engine produced them and when. Whole-pass figures: no scope applies here.</p>' +
      CH.nav(chs.map(c => ({ id: c.id, n: c.n, label: c.kicker }))) + chs.map(CH.chapter).join('');
    storyView = CH.mount(root, { tip: H.tip, draw: storyDraw });
  }

  /* ---------- render ---------- */
  function render() {
    if (storyView) { storyView.destroy(); storyView = null; }
    const lead = D.empty ? 'The engine has not run on this project yet.' : `${fmt(G.total)} observations to look at, ${fmt(S.recorded || 0)} leads recorded, ${fmt(HY.total)} hypotheses drafted.`;
    const sub = 'Proposals from the corpus, for you to decide.';
    const tabs = '<div class="hy-tabs"><div class="seg" role="group" aria-label="Hypotheses views">' + TABS.map(t => `<button type="button" aria-pressed="${st.tab === t[0]}" data-tab="${t[0]}">${t[1]}</button>`).join('') + '</div></div>';
    const details = strip() + (D.empty ? howTo() : '') + grounding() + queue() + rqChips() + leads() + hypotheses() + stats() + (D.empty ? '' : howTo());
    main.innerHTML = H.header({ title: 'Hypotheses', sub, level: 1, infoHtml: panel('The hypothesis engine: leads, their order, and the hypotheses drafted from them.', M.page) }) +
      `<p class="lead">${esc(lead)}</p>` +
      `<p class="hy-notice">${esc(D.notice || '')} Leads and hypotheses written by an agent are proposals; exploratory outputs are never counted as evidence.</p>` +
      tabs + (st.tab === 'story' ? '<div id="hy-story" class="hy-story"></div>' : details);
    main.querySelectorAll('[data-tab]').forEach(b => { b.onclick = () => { st.tab = b.dataset.tab; if (st.tab === 'story') { st.state = 'open'; st.rq = ''; } H.hash.set(st.tab === 'story' ? { tab: '', state: '', rq: '' } : { tab: 'details' }); render(); }; });
    if (st.tab === 'story') mountStory(); else wire();
  }
  function wire() {
    const on = (sel, fn) => main.querySelectorAll(sel).forEach(el => { el.onclick = e => { e.preventDefault(); fn(el); }; });
    const host = id => main.querySelector(`[data-host="${CSS.escape(id)}"]`);
    on('[data-rq]', el => { st.rq = el.dataset.rq; H.hash.set({ rq: st.rq || null }); render(); });
    on('[data-state]', el => { st.state = el.dataset.state; H.hash.set({ state: st.state === 'open' ? null : st.state }); render(); });
    on('[data-decide]', el => {
      const kind = el.dataset.decide, id = el.dataset.lead;
      const fields = kind === 'discard' ? [{ key: 'reason', label: 'Reason', options: D.discard_reasons || [] }, { key: 'note', label: 'Note (needed for other)' }] : [{ key: 'note', label: 'Note (optional)' }];
      ask(host(id), '/ui/act/lead-decide', { lead_id: id, decision: kind }, { label: kind === 'promote' ? 'Promote this lead?' : kind === 'park' ? 'Park this lead?' : 'Discard this lead?', fields });
    });
    on('[data-register]', el => ask(host(el.dataset.register), '/ui/act/hypothesis-register', { hypothesis_id: el.dataset.register }, { label: 'Register this hypothesis? Its version is then frozen.', fields: [] }));
    on('[data-abandon]', el => ask(host(el.dataset.abandon), '/ui/act/hypothesis-abandon', { hypothesis_id: el.dataset.abandon }, { label: 'Abandon this hypothesis?', fields: [{ key: 'reason', label: 'Reason', options: D.abandon_reasons || [] }, { key: 'note', label: 'Note (required)' }] }));
  }
  readHash(); render();
  window.addEventListener('hashchange', () => { readHash(); render(); });
  document.addEventListener('hub:theme', render);
});
