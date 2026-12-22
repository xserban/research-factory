# ruff: noqa: E501
"""The main hub's Autopilot page (`/autopilot/`): the master switch, one switch per eligible
project, the caps, the state of the timers and of the last run, and today's digest.

Invariants:
- Pure over already-read values apart from `collect`, which only reads (the settings fold, the
  heartbeat file, whether the timer unit exists, the digest). Nothing is written here; the one
  write is `POST /api/autopilot/configure`, which `site_server` hands to `autopilot_settings`.
- Every value from outside is HTML-escaped. No model is called.
- The hub never touches systemd: the page only says whether the timer file exists.
- The digest comes from `autopilot.latest_digest`, dumped to its JSON document; without one the page says
  that no digest is recorded.
- The hub token is in `<meta name='factory-token'>`; the script posts only to
  `/api/autopilot/configure`.
"""

from __future__ import annotations

import html
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from factory.config import Settings
from factory.services import autopilot
from factory.services.autopilot_settings import AutopilotSettings
from factory.services.site_kit_page import kit_page

TIMER_NAME: Final = "rf-autopilot-daily.timer"
FIELDS: Final = ("enabled", "projects", "daily_cap_usd", "screen_cap_per_project")


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def timer_path() -> Path:
    return Path.home() / ".config" / "systemd" / "user" / TIMER_NAME


def state_dir() -> Path | None:
    """The heartbeat folder: `autopilot.default_state_dir` (one rule for CLI, MCP and hub)."""
    return autopilot.default_state_dir()


def latest_digest(settings: Settings) -> dict[str, Any] | None:
    """The latest recorded digest as its JSON document, or None when none is recorded."""
    found = autopilot.latest_digest(settings)
    return None if found is None else found.model_dump(mode="json")


def _heartbeat(state: Path | None) -> dict[str, Any] | None:
    if state is None or not (state / "heartbeat.json").is_file():
        return None
    try:
        beat = json.loads((state / "heartbeat.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"unreadable": True}
    return beat if isinstance(beat, dict) else {"unreadable": True}


def collect(
    current: AutopilotSettings,
    eligible: Sequence[str],
    titles: Mapping[str, str],
    *,
    settings: Settings,
    state_dir: Path | None,
    timer_path: Path,
    digest: Callable[[Settings], dict[str, Any] | None] = latest_digest,
) -> dict[str, Any]:
    """The page's data, JSON-shaped: the setting, one row per eligible project, the timer and
    heartbeat state and the digest. A stored project outside `eligible` is never shown as active;
    `ineligible_stored` counts them."""
    return {
        "enabled": current.enabled,
        "configured": current.configured,
        "daily_cap_usd": current.daily_cap_usd,
        "screen_cap_per_project": current.screen_cap_per_project,
        "changed_by": current.actor,
        "changed_at": current.ts,
        "projects": [
            {"slug": s, "title": titles.get(s, s), "active": s in current.projects}
            for s in eligible
        ],
        "ineligible_stored": sum(1 for s in current.projects if s not in eligible),
        "timers": {"installed": timer_path.is_file(), "path": str(timer_path)},
        "heartbeat": _heartbeat(state_dir),
        "digest": digest(settings),
    }


def parse_body(body: Mapping[str, Any]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """The keyword arguments of `autopilot_settings.configure` from a request body, and the
    (field, reason) refusals. A refusal means nothing is written."""
    bad: list[tuple[str, str]] = [(k, "unknown field") for k in body if k not in FIELDS]
    kw: dict[str, Any] = {}
    if "enabled" in body:
        if isinstance(body["enabled"], bool):
            kw["enabled"] = body["enabled"]
        else:
            bad.append(("enabled", "must be true or false"))
    if "projects" in body:
        p = body["projects"]
        if isinstance(p, list) and all(isinstance(s, str) for s in p):
            kw["projects"] = tuple(p)
        else:
            bad.append(("projects", "must be a list of project slugs"))
    if "daily_cap_usd" in body:
        v = body["daily_cap_usd"]
        if isinstance(v, int | float) and not isinstance(v, bool):
            kw["daily_cap_usd"] = float(v)
        else:
            bad.append(("daily_cap_usd", "must be a number"))
    if "screen_cap_per_project" in body:
        v = body["screen_cap_per_project"]
        if isinstance(v, int) and not isinstance(v, bool):
            kw["screen_cap_per_project"] = v
        else:
            bad.append(("screen_cap_per_project", "must be a whole number"))
    if not body:
        bad.append(("body", "nothing to change: give " + ", ".join(FIELDS)))
    return kw, bad


def settings_json(now: AutopilotSettings) -> dict[str, object]:
    """The response of a successful configure and the data the script refreshes from."""
    return {
        "ok": True,
        "enabled": now.enabled,
        "projects": list(now.projects),
        "daily_cap_usd": now.daily_cap_usd,
        "screen_cap_per_project": now.screen_cap_per_project,
        "changed_by": now.actor,
        "changed_at": now.ts,
    }


def _info(text: str) -> str:
    return (
        f"<button type=button class=info data-tip='{_e(text)}' aria-label='About this'>i</button>"
    )


def _switch(label_id: str, on: bool, extra: str = "") -> str:
    return (
        f"<button type=button class=ap-sw role=switch {extra} "
        f"aria-checked={'true' if on else 'false'} "
        f"aria-labelledby='{label_id}'><span class=ap-knob></span></button>"
    )


def _fmt_time(value: object) -> str:
    return _e(str(value).replace("T", " ")[:19]) if value else "-"


def _state_card(p: Mapping[str, Any]) -> str:
    timers = p["timers"]
    beat = p["heartbeat"]
    out = [
        "<section class='card ap-card' aria-labelledby=ap-h-state><h2 id=ap-h-state>State"
        + _info(
            "The timers fire every day even when the autopilot is off; off only makes each run do nothing. The page never starts or stops a timer."
        )
        + "</h2>",
        "<p class=ap-row><b>"
        + ("Timers installed" if timers["installed"] else "Timers not installed")
        + f"</b> <span class=meta>{_e(timers['path'])}</span></p>",
    ]
    if beat is None:
        out.append("<p class=ap-row><b>Last run</b> <span class=meta>No run yet</span></p>")
    elif beat.get("unreadable"):
        out.append(
            "<p class=ap-row><b>Last run</b> <span class=meta>the heartbeat file cannot be read</span></p>"
        )
    else:
        verdict = "a step failed" if beat.get("failed") else "all steps passed"
        out.append(
            f"<p class=ap-row><b>Last run</b> <span class=meta>{_fmt_time(beat.get('start'))} to "
            f"{_fmt_time(beat.get('end'))}, {verdict}</span></p>"
        )
        rows = "".join(
            f"<tr><td>{_e(s.get('step', ''))}</td><td><span class='chip ap-exit' data-ok={'true' if s.get('exit_status') == 0 else 'false'}>"
            f"exit {_e(s.get('exit_status', '?'))}</span></td><td class=mono>{_e(s.get('duration_ms', 0))} ms</td></tr>"
            for s in beat.get("steps", [])
            if isinstance(s, dict)
        )
        if rows:
            out.append(f"<table class=t><tbody>{rows}</tbody></table>")
    return "".join(out) + "</section>"


def _ineligible_note(n: int) -> str:
    if n <= 0:
        return ""
    noun = "stored project is" if n == 1 else "stored projects are"
    return f"<p class=meta>{n} {noun} not eligible and is ignored.</p>"


def _controls_card(p: Mapping[str, Any]) -> str:
    on = bool(p["enabled"])
    who = (
        f"Last changed by {_e(p['changed_by'])} at {_fmt_time(p['changed_at'])}."
        if p["changed_at"]
        else "No setting recorded yet: the autopilot is off."
    )
    rows = "".join(
        f"<li class=ap-proj><span id='ap-p-{_e(r['slug'])}'>{_e(r['title'])} <span class='mono meta'>{_e(r['slug'])}</span></span>"
        + _switch(f"ap-p-{_e(r['slug'])}", bool(r["active"]), f"data-slug='{_e(r['slug'])}'")
        + "</li>"
        for r in p["projects"]
    )
    projects = (
        f"<ul class=ap-projs>{rows}</ul>"
        if rows
        else "<p class=meta>No project can be switched on: none is eligible.</p>"
    )
    return (
        "<section class='card ap-card' aria-labelledby=ap-h-ctl><h2 id=ap-h-ctl>Control</h2>"
        "<div class=ap-master><span id=ap-master-label class=ap-big>Autopilot"
        + _info(
            "On: each day the factory screens new papers and fetches full texts for the active projects, within the caps below, and lists the day's top five. Nothing enters a project's screening without your approval of the weekly plan."
        )
        + "</span>"
        + f"<button id=ap-master type=button class=ap-sw role=switch aria-checked={'true' if on else 'false'} aria-labelledby=ap-master-label><span class=ap-knob></span></button></div>"
        "<p class=note>When on, it screens and fetches for the projects switched on below, and nothing more.</p>"
        "<h3>Projects"
        + _info(
            "Only projects switched on are touched. Projects with confidential paper reviews are not listed."
        )
        + "</h3>"
        + projects
        + "<h3>Caps</h3><div class=ap-caps>"
        f"<label>Daily cap (USD)<input id=ap-cap type=number step=0.5 min=0 value='{_e(p['daily_cap_usd'])}' data-saved='{_e(p['daily_cap_usd'])}'></label>"
        f"<label>Screening cap per project<input id=ap-screen type=number step=1 min=1 value='{_e(p['screen_cap_per_project'])}' data-saved='{_e(p['screen_cap_per_project'])}'></label>"
        "</div>"
        + _ineligible_note(int(p.get("ineligible_stored", 0)))
        + f"<p id=ap-line class=meta role=status>{who}</p></section>"
    )


def _digest_card(d: Mapping[str, Any] | None) -> str:
    head = "<section class='card ap-card ap-wide' aria-labelledby=ap-h-dig><h2 id=ap-h-dig>Today's digest"
    head += (
        _info(
            "The five best-ranked new papers since the last digest and one line of counts per active project. Made without a model."
        )
        + "</h2>"
    )
    if d is None:
        return head + "<p class=meta>No digest recorded yet</p></section>"
    out = [head, f"<p class=meta>{_e(d.get('day', ''))}"]
    if d.get("since"):
        out.append(f", since {_fmt_time(d['since'])}")
    out.append("</p>")
    if not d.get("ranker_trained"):
        out.append("<p class=ap-warn>Ordered by date: the ranker is not trained yet</p>")
    items = []
    for t in d.get("top", []):
        title = _e(t.get("title") or "(untitled)")
        link = f"<a href='{_e(t['url'])}'>{title}</a>" if t.get("url") else title
        score = (
            f" <span class='mono meta'>{t['score']:.2f}</span>"
            if isinstance(t.get("score"), int | float)
            else ""
        )
        badges = "".join(f"<span class=chip>{_e(b)}</span>" for b in t.get("badges", []))
        items.append(f"<li>{link}{score} {badges}</li>")
    out.append(
        "<ol class=ap-top>" + "".join(items) + "</ol>" if items else "<p class=meta>No papers.</p>"
    )
    rows = "".join(
        f"<tr><td>{_e(r.get('slug'))}</td><td>{_e(r.get('new_candidates'))} new</td><td>{_e(r.get('screened'))} screened</td>"
        f"<td>{_e(r.get('includes'))} included</td><td>{_e(r.get('fulltexts'))} full texts</td>"
        f"<td>{_e(r.get('waiting'))} waiting</td><td>{_e(r.get('failed_runs'))} failed runs</td></tr>"
        for r in d.get("projects", [])
    )
    if rows:
        out.append(f"<table class=t><tbody>{rows}</tbody></table>")
    c = d.get("cost") or {}
    out.append(
        f"<p class=meta>Spent ${float(c.get('spent_usd', 0)):.2f} of ${float(c.get('cap_usd', 0)):.2f} today"
        + (f", {_e(c['unpriced_runs'])} unpriced" if c.get("unpriced_runs") else "")
        + "</p>"
    )
    return "".join(out) + "</section>"


_CSS: Final = """
.ap-grid{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:var(--gap);align-items:start}
.ap-wide{grid-column:1/-1}
@media (max-width:1100px){.ap-grid{grid-template-columns:1fr}}
.ap-card h2{font:600 var(--t-l)/1.3 var(--f-ui);margin:0 0 12px}
.ap-card h3{font:600 var(--t-m,var(--t-s))/1.3 var(--f-ui);margin:18px 0 8px}
.ap-master{display:flex;align-items:center;justify-content:space-between;gap:16px}
.ap-big{font:400 var(--t-l)/1.2 var(--f-display)}
.ap-sw{position:relative;flex:none;width:44px;height:26px;border-radius:999px;border:0;background:var(--line);cursor:pointer;padding:0;transition:background .15s}
.ap-sw[aria-checked=true]{background:var(--acc)}
.ap-sw[disabled]{opacity:.5;cursor:progress}
.ap-sw:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.ap-knob{position:absolute;top:3px;left:3px;width:20px;height:20px;border-radius:50%;background:var(--bg);transition:transform .15s}
.ap-sw[aria-checked=true] .ap-knob{transform:translateX(18px)}
.ap-projs{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}
.ap-proj{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid var(--hair)}
.ap-caps{display:flex;gap:20px;flex-wrap:wrap}
.ap-caps label{display:flex;flex-direction:column;gap:6px;font-size:var(--t-s);color:var(--mut)}
.ap-caps input{font:400 var(--t-s) var(--f-mono);width:150px;height:34px;padding:0 10px;border-radius:var(--r-s);border:1px solid var(--line);background:var(--raised);color:var(--fg)}
.ap-row{margin:0 0 8px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
.ap-exit[data-ok=false]{background:var(--acc-soft);color:var(--fg);box-shadow:inset 0 0 0 1px var(--acc)}
.ap-warn{margin:0 0 10px;font-size:var(--t-s);color:var(--fg);background:var(--acc-soft);padding:6px 10px;border-radius:var(--r-s);display:inline-block}
.ap-top{margin:0 0 14px;padding-left:20px;display:flex;flex-direction:column;gap:6px}
"""

_JS: Final = r"""(function(){
'use strict';
var meta=document.querySelector('meta[name=factory-token]'),TOKEN=meta?meta.content:'';
var line=document.getElementById('ap-line'),master=document.getElementById('ap-master');
var cap=document.getElementById('ap-cap'),screen=document.getElementById('ap-screen');
var projSw=function(){return Array.prototype.slice.call(document.querySelectorAll('.ap-sw[data-slug]'));};
var pop=document.createElement('div');pop.className='pop';pop.setAttribute('role','tooltip');document.body.appendChild(pop);
function showPop(el){pop.textContent=el.dataset.tip||'';pop.style.display='block';var b=el.getBoundingClientRect();
 pop.style.left=Math.max(8,Math.min(innerWidth-pop.offsetWidth-8,b.left))+'px';pop.style.top=(b.bottom+6)+'px';}
document.addEventListener('mouseover',function(e){var t=e.target.closest&&e.target.closest('.info');if(t)showPop(t);});
document.addEventListener('mouseout',function(e){if(e.target.closest&&e.target.closest('.info'))pop.style.display='none';});
document.addEventListener('focusin',function(e){var t=e.target.closest&&e.target.closest('.info');if(t)showPop(t);});
function issues(r){return ((r&&r.issues)||[]).map(function(i){return i.field+': '+i.reason;}).join('; ')||'refused';}
function post(body){
 return fetch('/api/autopilot/configure',{method:'POST',headers:{'Content-Type':'application/json','X-Factory-Token':TOKEN},body:JSON.stringify(body)})
 .then(function(r){return r.json().catch(function(){return {ok:false,issues:[{field:'response',reason:'status '+r.status}]};});})
 .catch(function(e){return {ok:false,issues:[{field:'request',reason:String(e)}]};});
}
function setSw(el,on){el.setAttribute('aria-checked',on?'true':'false');}
function apply(s){
 setSw(master,s.enabled);
 projSw().forEach(function(b){setSw(b,s.projects.indexOf(b.dataset.slug)>=0);});
 cap.value=cap.dataset.saved=s.daily_cap_usd;screen.value=screen.dataset.saved=s.screen_cap_per_project;
}
function send(body,controls,after){
 controls.forEach(function(c){c.disabled=true;});
 return post(body).then(function(r){
  controls.forEach(function(c){c.disabled=false;});
  if(r&&r.ok){apply(r);line.textContent='Saved.';}
  else{line.textContent='Not saved - '+issues(r);cap.value=cap.dataset.saved;screen.value=screen.dataset.saved;}
  if(after)after(r);
 });
}
master.addEventListener('click',function(){send({enabled:master.getAttribute('aria-checked')!=='true'},[master]);});
projSw().forEach(function(b){b.addEventListener('click',function(){
 var on=projSw().filter(function(x){return x!==b&&x.getAttribute('aria-checked')==='true';}).map(function(x){return x.dataset.slug;});
 if(b.getAttribute('aria-checked')!=='true')on.push(b.dataset.slug);
 send({projects:on},[b]);
});});
cap.addEventListener('change',function(){send({daily_cap_usd:parseFloat(cap.value)},[cap]);});
screen.addEventListener('change',function(){send({screen_cap_per_project:parseInt(screen.value,10)},[screen]);});
})();
"""


def render(p: Mapping[str, Any], hub_token: str) -> str:
    """The page for a payload from `collect`."""
    body = (
        "<header class=mh-head><h1>Autopilot</h1><p>Runs the factory's daily routine for the "
        "projects you switch on. Off, every run does nothing.</p></header>"
        f"<div class=ap-grid>{_controls_card(p)}{_state_card(p)}{_digest_card(p['digest'])}</div>"
    )
    return kit_page(
        "Autopilot",
        body,
        "autopilot",
        css=_CSS,
        head=f"<meta name='factory-token' content='{_e(hub_token)}'>",
        script=_JS,
    )


def render_off(hub_token: str) -> str:
    """The page when the hub runs without the factory environment."""
    body = (
        "<header class=mh-head><h1>Autopilot</h1><p>The factory scope is off on this hub, so the "
        "autopilot cannot be shown or changed here. Use <code>factory autopilot</code>.</p></header>"
    )
    return kit_page(
        "Autopilot",
        body,
        "autopilot",
        head=f"<meta name='factory-token' content='{_e(hub_token)}'>",
    )
