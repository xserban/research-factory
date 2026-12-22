# ruff: noqa: E501  (the embedded JavaScript has long lines)
"""The main hub's Autopilot page (`/autopilot/`) and its one write, `POST /api/autopilot/configure`.

Render tests run on fixture payloads; the served tests use the factory feed's world (two projects)
and the hub token; the click tests drive the switches in headless Chromium (skipped without it)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from factory.clock import FixedClock
from factory.config import Settings
from factory.services import autopilot_settings as aps
from factory.services import site_autopilot as sa
from factory.services.context import Project
from factory.services.site_chrome import HUB_NAV
from tests.helpers import SESSION
from tests.test_factory_feed import world  # noqa: F401 - `world` is a fixture
from tests.test_factory_feed_actions import six  # noqa: F401 - a fixture
from tests.test_site_create import _hub_token, _req
from tests.test_site_factory_feed import _serve

DIGEST: dict[str, Any] = {
    "day": "2026-12-21",
    "cutoff": "2026-12-21T06:00:00+00:00",
    "since": None,
    "ranker_trained": True,
    "top": [
        {
            "title": "Alpha <b>paper</b>",
            "url": "https://arxiv.org/abs/2412.00001",
            "score": 0.91,
            "badges": ["alpha"],
        },
        {"title": "No link paper", "url": None, "score": None, "badges": []},
    ],
    "projects": [
        {
            "slug": "alpha",
            "new_candidates": 7,
            "screened": 5,
            "includes": 2,
            "fulltexts": 1,
            "waiting": 3,
            "failed_runs": 0,
        }
    ],
    "cost": {"spent_usd": 1.25, "cap_usd": 5.0, "unpriced_runs": 1},
}


def _payload(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "enabled": False,
        "configured": False,
        "daily_cap_usd": 5.0,
        "screen_cap_per_project": 20,
        "changed_by": None,
        "changed_at": None,
        "projects": [
            {"slug": "alpha", "title": "Alpha <i>title</i>", "active": True},
            {"slug": "beta", "title": "Beta", "active": False},
        ],
        "timers": {"installed": False, "path": "/x/rf-autopilot-daily.timer"},
        "heartbeat": None,
        "digest": None,
    }
    base.update(kw)
    return base


# --- render ---


def test_render_shows_switch_states_titles_caps_and_escapes() -> None:
    html = sa.render(_payload(enabled=True), "TOK")
    assert "name='factory-token' content='TOK'" in html
    assert re.search(r"id=ap-master[^>]*role=switch[^>]*aria-checked=true", html)
    assert re.search(r"data-slug='alpha'[^>]*aria-checked=true", html)
    assert re.search(r"data-slug='beta'[^>]*aria-checked=false", html)
    assert "Alpha &lt;i&gt;title&lt;/i&gt;" in html and "<i>title" not in html
    assert "value='5.0'" in html or "value='5'" in html
    assert "value='20'" in html
    assert "class=info" in html  # an info panel explains the switch


def test_render_off_state_and_nav_link() -> None:
    html = sa.render(_payload(), "T")
    assert re.search(r"id=ap-master[^>]*aria-checked=false", html)
    assert "href='/autopilot/' aria-current='page'" in html
    assert ("autopilot", "Autopilot", "/autopilot/") in HUB_NAV


def test_render_no_eligible_projects_says_so() -> None:
    assert "No project can be switched on" in sa.render(_payload(projects=[]), "T")


def test_render_state_lines_no_run_yet_and_timers() -> None:
    html = sa.render(_payload(), "T")
    assert "No run yet" in html and "Timers not installed" in html
    html = sa.render(
        _payload(
            timers={"installed": True, "path": "p"},
            heartbeat={
                "start": "2026-12-21T06:00:00+01:00",
                "end": "2026-12-21T06:03:00+01:00",
                "failed": True,
                "steps": [
                    {"step": "feed", "command": "feed run", "exit_status": 0, "duration_ms": 10},
                    {"step": "watch", "command": "watch run", "exit_status": 3, "duration_ms": 20},
                ],
            },
        ),
        "T",
    )
    assert "Timers installed" in html and "feed" in html and "exit 3" in html and "exit 0" in html


def test_render_digest_none_and_untrained() -> None:
    assert "No digest recorded yet" in sa.render(_payload(), "T")
    html = sa.render(_payload(digest={**DIGEST, "ranker_trained": False}), "T")
    assert "Ordered by date: the ranker is not trained yet" in html
    ok = sa.render(_payload(digest=DIGEST), "T")
    assert "Ordered by date" not in ok
    assert "<a href='https://arxiv.org/abs/2412.00001'" in ok
    assert "Alpha &lt;b&gt;paper&lt;/b&gt;" in ok and "<b>paper" not in ok
    assert "No link paper" in ok and "2026-12-21" in ok
    assert "$1.25" in ok and "$5.00" in ok and "1 unpriced" in ok


# --- collect ---


def test_collect_reads_heartbeat_timer_and_digest(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    (state / "heartbeat.json").write_text(
        json.dumps({"start": "s", "end": "e", "failed": False, "steps": []})
    )
    timer = tmp_path / "t.timer"
    timer.write_text("x")
    titles = {"alpha": "A"}
    settings = Settings(root=tmp_path, user="u")
    cur = aps.AutopilotSettings(enabled=True, projects=("alpha",))
    out = sa.collect(
        cur,
        ["alpha", "beta"],
        titles,
        settings=settings,
        state_dir=state,
        timer_path=timer,
        digest=lambda _s: DIGEST,
    )
    assert out["timers"]["installed"] is True
    assert out["heartbeat"]["failed"] is False and out["digest"] == DIGEST
    assert out["projects"] == [
        {"slug": "alpha", "title": "A", "active": True},
        {"slug": "beta", "title": "beta", "active": False},
    ]


def test_collect_absent_or_unreadable_heartbeat(tmp_path: Path) -> None:
    settings = Settings(root=tmp_path, user="u")
    cur = aps.AutopilotSettings()
    kw: dict[str, Any] = {
        "settings": settings,
        "timer_path": tmp_path / "none",
        "digest": lambda _s: None,
    }
    assert sa.collect(cur, [], {}, state_dir=tmp_path / "nostate", **kw)["heartbeat"] is None
    (tmp_path / "heartbeat.json").write_text("{not json")
    assert sa.collect(cur, [], {}, state_dir=tmp_path, **kw)["heartbeat"] == {"unreadable": True}


def test_state_dir_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AUTOPILOT_STATE_DIR", str(tmp_path))
    assert sa.state_dir() == tmp_path


def test_latest_digest_adapter_returns_none_without_a_record(tmp_path: Path) -> None:
    assert sa.latest_digest(Settings(root=tmp_path, user="u")) is None


# --- served ---


@pytest.fixture
def served(
    six: tuple[Settings, Project, Project],  # noqa: F811
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[tuple[int, Settings]]:
    settings = six[0]
    monkeypatch.setenv("AUTOPILOT_STATE_DIR", str(tmp_path / "nostate"))
    httpd, port = _serve(settings, clock)
    yield port, settings
    httpd.shutdown()
    httpd.server_close()


def test_page_is_served_with_bar_link_and_a_switch_per_project(
    served: tuple[int, Settings],
) -> None:
    port, _ = served
    status, body = _req(port, "GET", "/autopilot/")
    assert status == 200 and "class=hubbar" in body
    assert "id=ap-master" in body and "data-slug='alpha'" in body and "data-slug='beta'" in body
    assert "No run yet" in body
    assert "href='/autopilot/'" in _req(port, "GET", "/")[1]
    assert _req(port, "GET", "/autopilot")[0] == 301


def test_configure_good_token_writes_one_event(
    served: tuple[int, Settings], clock: FixedClock
) -> None:
    port, settings = served
    token = _hub_token(port, "/autopilot/")
    status, text = _req(
        port,
        "POST",
        "/api/autopilot/configure",
        {"enabled": True, "projects": ["alpha"], "daily_cap_usd": 3.5},
        token,
    )
    assert status == 200, text
    got = json.loads(text)
    assert got["ok"] is True and got["enabled"] is True and got["projects"] == ["alpha"]
    assert got["daily_cap_usd"] == 3.5 and got["screen_cap_per_project"] == 20
    now = aps.current(settings, clock=clock)
    assert now.enabled and now.projects == ("alpha",) and now.actor is not None


def test_configure_bad_or_missing_token_is_403_and_writes_nothing(
    served: tuple[int, Settings], clock: FixedClock
) -> None:
    port, settings = served
    assert _req(port, "POST", "/api/autopilot/configure", {"enabled": True}, "wrong")[0] == 403
    assert _req(port, "POST", "/api/autopilot/configure", {"enabled": True})[0] == 403
    assert not aps.current(settings, clock=clock).configured


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"daily_cap_usd": -1}, "daily_cap_usd"),
        ({"daily_cap_usd": "5"}, "daily_cap_usd"),
        ({"daily_cap_usd": True}, "daily_cap_usd"),
        ({"screen_cap_per_project": 0}, "screen_cap_per_project"),
        ({"screen_cap_per_project": 2.5}, "screen_cap_per_project"),
        ({"enabled": "yes"}, "enabled"),
        ({"projects": "alpha"}, "projects"),
        ({"projects": ["nosuch"]}, "projects"),
        ({"surprise": 1}, "surprise"),
        ({}, "body"),
    ],
)
def test_configure_invalid_is_400_with_field_and_writes_nothing(
    served: tuple[int, Settings], clock: FixedClock, body: dict[str, Any], field: str
) -> None:
    port, settings = served
    token = _hub_token(port, "/autopilot/")
    status, text = _req(port, "POST", "/api/autopilot/configure", body, token)
    assert status == 400, text
    issues = json.loads(text)["issues"]
    assert any(i["field"] == field and i["reason"] for i in issues)
    assert not aps.current(settings, clock=clock).configured


def test_configure_without_the_factory_environment_is_503(
    six: tuple[Settings, Project, Project],  # noqa: F811
    clock: FixedClock,
) -> None:
    settings = six[0]
    httpd, port = _serve(settings, clock, env=False)
    try:
        token = _hub_token(port, "/autopilot/")
        assert _req(port, "POST", "/api/autopilot/configure", {"enabled": True}, token)[0] == 503
        assert _req(port, "GET", "/autopilot/")[0] == 200  # the page says it is off
    finally:
        httpd.shutdown()
        httpd.server_close()


# --- clicks (headless Chromium) ---

import shutil  # noqa: E402

from tests import test_site_factory_feed_page as fp  # noqa: E402

DRIVER = r"""<script>
(function () {
  var SCENARIO = __SCENARIO__, out = {steps: {}};
  var $ = function (s) { return document.querySelector(s); };
  var tick = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
  async function until(f, what) { for (var i = 0; i < 100; i++) { if (f()) return; await tick(100); } throw new Error('timeout: ' + what); }
  async function run() {
    var m = $('#ap-master');
    out.steps.master_before = m.getAttribute('aria-checked');
    if (SCENARIO === 'master') {
      m.click();
      await until(function () { return m.getAttribute('aria-checked') === 'true'; }, 'master on');
      out.steps.master_after = m.getAttribute('aria-checked');
      out.steps.line = ($('#ap-line') || {}).textContent || '';
    } else if (SCENARIO === 'project') {
      var p = $('[data-slug=alpha]');
      out.steps.before = p.getAttribute('aria-checked');
      p.click();
      await until(function () { return p.getAttribute('aria-checked') === 'true'; }, 'alpha on');
      out.steps.after = p.getAttribute('aria-checked');
      out.steps.beta = $('[data-slug=beta]').getAttribute('aria-checked');
    } else if (SCENARIO === 'cap') {
      var c = $('#ap-cap'); c.value = '2.5'; c.dispatchEvent(new Event('change', {bubbles: true}));
      await until(function () { return /Saved/.test($('#ap-line').textContent); }, 'saved');
      out.steps.line = $('#ap-line').textContent;
      var bad = $('#ap-cap'); bad.value = '-3'; bad.dispatchEvent(new Event('change', {bubbles: true}));
      await until(function () { return /daily_cap_usd/.test($('#ap-line').textContent); }, 'refused');
      out.steps.refused = $('#ap-line').textContent; out.steps.restored = $('#ap-cap').value;
    }
    out.done = true;
  }
  function finish(err) {
    if (err) window.__rfErrors.push('driver: ' + (err && err.stack ? err.stack : String(err)));
    out.errors = window.__rfErrors;
    var pre = document.createElement('pre'); pre.id = 'rf-clicks';
    pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }
  window.addEventListener('load', function () { run().then(function () { finish(); }, finish); });
})();
</script>
"""

browser = pytest.mark.skipif(shutil.which("chromium") is None, reason="chromium is not on PATH")


@browser
@pytest.mark.browser
def test_click_master_switch_turns_the_autopilot_on(
    served: tuple[int, Settings], clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fp, "DRIVER", DRIVER)
    port, settings = served
    result = fp._drive(port, "/autopilot/", "master")
    assert result["done"] and not result["errors"], result
    assert result["steps"]["master_before"] == "false" and result["steps"]["master_after"] == "true"
    assert aps.current(settings, clock=clock).enabled is True


@browser
@pytest.mark.browser
def test_click_project_switch_activates_only_that_project(
    served: tuple[int, Settings], clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fp, "DRIVER", DRIVER)
    port, settings = served
    result = fp._drive(port, "/autopilot/", "project")
    assert result["done"] and not result["errors"], result
    s = result["steps"]
    assert (s["before"], s["after"], s["beta"]) == ("false", "true", "false")
    assert aps.current(settings, clock=clock).projects == ("alpha",)


@browser
@pytest.mark.browser
def test_click_cap_saves_and_a_refusal_restores_the_field(
    served: tuple[int, Settings], clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fp, "DRIVER", DRIVER)
    port, settings = served
    result = fp._drive(port, "/autopilot/", "cap")
    assert result["done"] and not result["errors"], result
    assert result["steps"]["restored"] == "2.5"
    assert aps.current(settings, clock=clock).daily_cap_usd == 2.5
    _ = SESSION


def test_script_posts_only_the_changed_field() -> None:
    """Each control sends its own field alone, so a stale page cannot overwrite the others."""
    script = sa._JS
    assert "send({enabled:master.getAttribute('aria-checked')!=='true'}" in script
    assert "send({projects:on}" in script
    assert "send({daily_cap_usd:parseFloat(cap.value)}" in script
    assert "send({screen_cap_per_project:parseInt(screen.value,10)}" in script
    bodies = re.findall(r"send\(\{([^}]*)\}", script)
    assert [len(b.split(":", 1)[0].split(",")) for b in bodies] == [1, 1, 1, 1]
    assert "post(body)" in script and script.count("JSON.stringify(body)") == 1


def test_collect_shows_a_dropped_project_nowhere_as_active(tmp_path: Path) -> None:
    settings = Settings(root=tmp_path, user="u")
    cur = aps.AutopilotSettings(enabled=True, projects=("alpha", "gone"))
    out = sa.collect(
        cur,
        ["alpha", "beta"],
        {},
        settings=settings,
        state_dir=None,
        timer_path=tmp_path / "t",
        digest=lambda _s: None,
    )
    assert [p["slug"] for p in out["projects"] if p["active"]] == ["alpha"]
    assert out["ineligible_stored"] == 1
    html = sa.render(out, "T")
    assert "1 stored project is not eligible" in html
    assert "ineligible" not in sa.render({**out, "ineligible_stored": 0}, "T")
