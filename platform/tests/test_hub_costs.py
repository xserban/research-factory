"""Hub costs payload (page "Costs & runs"): run-cost grouping, budgets, ops files."""

from __future__ import annotations

from typing import Any

from factory.services import hub_build as hb
from factory.services import hub_costs as hc
from factory.services.context import Project
from factory.services.run_costs import RunCost
from tests.test_hub_build import world  # noqa: F401  (fixture)
from tests.test_hub_payloads_flow import listed_miners  # noqa: F401  (fixture)


def run(run_id: str, stage: str, model: str, started: str, cost: float | None) -> RunCost:
    return RunCost(
        run_id=run_id,
        stage=stage,
        model=model,
        miner=None,
        started_at=started,
        outcome="ok",
        exit_status=0,
        units=2,
        units_source="mcp-counter",
        cost_usd=cost,
        cost_source=None if cost is None else "reported-by-cli",
        cost_per_unit_usd=None if cost is None else cost / 2,
        input_tokens=1,
        output_tokens=1,
        cache_read_tokens=1,
        cache_write_tokens=1,
        tokens_per_unit=2.0,
        turns=3,
        duration_ms=1000,
        complete=cost is not None,
        malformed_lines=0,
        log_source="none",
    )


def test_over_time_sums_per_day_and_aligns_series() -> None:
    rows = [
        run("run_aaaaaaaa", "screen", "m1", "2026-11-01T10:00:00Z", 1.5),
        run("run_bbbbbbbb", "screen", "m1", "2026-11-01T11:00:00Z", 0.5),
        run("run_cccccccc", "mine:x", "m2", "2026-11-03T00:00:00Z", 4.0),
        run("run_dddddddd", "mine:x", "m2", "2026-11-04T00:00:00Z", None),
    ]
    out = hc.over_time(rows)
    assert out["days"] == ["2026-11-01", "2026-11-03"]
    assert out["by_stage"] == {"mine:x": [0.0, 4.0], "screen": [2.0, 0.0]}
    assert out["by_model"] == {"m1": [2.0, 0.0], "m2": [0.0, 4.0]}
    assert all(len(v) == len(out["days"]) for v in out["by_stage"].values())


def test_over_time_is_empty_without_priced_runs() -> None:
    assert hc.over_time([]) == {"days": [], "by_stage": {}, "by_model": {}, "by_miner": {}}


def test_build_on_a_project_without_runs(world: Project) -> None:  # noqa: F811
    data: dict[str, Any] = hc.build(hb.HubContext(world))
    assert data["ready"] is True
    assert set(hc.METHODS) <= set(data["methods"])
    assert data["groups"] == [] and data["runs"] == [] and data["growth"] == {}
    assert data["summary"]["runs"] == 0 and data["summary"]["cost"] is None
    assert data["summary"]["caveat"]
    assert data["budgets"]["lines"] == [] or all("share" in ln for ln in data["budgets"]["lines"])
    assert data["ops"] == {"groups": [], "files": 0, "unlinked": 0, "file_cap": hc.FILE_CAP}
    assert all({"model", "events"} <= set(m) for m in data["events_per_model"])


def test_ops_files_are_grouped_and_unlinked_first(world: Project) -> None:  # noqa: F811
    ops = world.paths.dir / "ops"
    (ops / "batch").mkdir(parents=True)
    (ops / "layerA-1.txt").write_text("a", encoding="utf-8")
    (ops / "layerA-2.txt").write_text("bb", encoding="utf-8")
    (ops / "batch" / "mineD_x.log").write_text("c", encoding="utf-8")
    data = hc.build(hb.HubContext(world))["ops"]
    assert data["files"] == 3
    assert data["unlinked"] == len(data["groups"]) == 2
    by = {(g["folder"], g["prefix"]): g for g in data["groups"]}
    assert by[(".", "layerA")]["files"] == 2 and by[(".", "layerA")]["size"] == 3
    assert [f["path"] for f in by[(".", "layerA")]["listed"]] == ["layerA-1.txt", "layerA-2.txt"]
    assert by[("batch", "mineD")]["linked"] is False and by[("batch", "mineD")]["run_ids"] == []


def test_ops_listing_is_capped_but_counts_are_exact(world: Project) -> None:  # noqa: F811
    ops = world.paths.dir / "ops"
    ops.mkdir()
    for i in range(hc.FILE_CAP + 3):
        (ops / f"big-{i:04d}.txt").write_text("x", encoding="utf-8")
    group = hc.build(hb.HubContext(world))["ops"]["groups"][0]
    assert group["files"] == hc.FILE_CAP + 3 and len(group["listed"]) == hc.FILE_CAP


def _miner_run(
    run_id: str, miner: str | None, day: str, cost: float | None, tin: int, tout: int
) -> RunCost:
    return run(run_id, "mine:x" if miner else "screen", "m1", f"{day}T10:00:00Z", cost).model_copy(
        update={"miner": miner, "input_tokens": tin, "output_tokens": tout}
    )


def test_over_time_has_cost_per_miner_aligned_to_the_days() -> None:
    rows = [
        _miner_run("run_aaaaaaaa", "m-a", "2026-11-01", 1.0, 1, 1),
        _miner_run("run_bbbbbbbb", "m-a", "2026-11-03", 2.0, 1, 1),
        _miner_run("run_cccccccc", "m-b", "2026-11-03", 4.0, 1, 1),
        _miner_run("run_dddddddd", None, "2026-11-03", 8.0, 1, 1),  # no miner: left out
        _miner_run("run_eeeeeeee", "m-b", "2026-11-05", None, 1, 1),  # unpriced: left out
    ]
    out = hc.over_time(rows)
    assert out["days"] == ["2026-11-01", "2026-11-03"]
    assert out["by_miner"] == {"m-a": [1.0, 2.0], "m-b": [0.0, 4.0]}


def test_runs_and_groups_carry_total_input_and_output_tokens() -> None:
    rows = [
        _miner_run("run_aaaaaaaa", "m-a", "2026-11-01", 1.0, 100, 10),
        _miner_run("run_bbbbbbbb", "m-a", "2026-11-02", 2.0, 300, 30),
        _miner_run("run_cccccccc", None, "2026-11-02", 2.0, 5, 1),
    ]
    out = hc._runs(rows)
    assert [(r["input_tokens"], r["output_tokens"]) for r in out] == [(100, 10), (300, 30), (5, 1)]
    totals = hc._group_tokens(rows)
    assert totals[("mine:x", "m-a", "m1")] == (400, 40)
    assert totals[("screen", None, "m1")] == (5, 1)
    assert sum(t[0] for t in totals.values()) == sum(r["input_tokens"] for r in out)
