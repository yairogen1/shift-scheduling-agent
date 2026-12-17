"""The CSP / LLM-only / agent comparison (tests/CASES.md C1-C10). No network: fake model.

Red stage: EMPTY_IMPL=eval.csp_comparison:run_scenario,eval.csp_comparison:to_markdown,\
eval.csp_comparison:svg_chart,eval.csp_comparison:import_llm_only,eval.csp_comparison:ground_truth \
pytest tests/test_csp_comparison.py
"""

import json

import pytest

from eval.csp_comparison import (
    SCENARIOS,
    ground_truth,
    import_llm_only,
    load_runs,
    run,
    run_scenario,
    svg_chart,
    to_markdown,
)
from tests.test_agent_loop import FakeClient, _completion
from tests.test_llm_only import _Chunk
from tools.state import SchedulingState

BY_ID = {s["id"]: s for s in SCENARIOS}
FIELDS = ("date", "shift", "skill", "employee_id")


def baseline_answer():
    rows = SchedulingState.fresh().current["2027-01-03"]
    return json.dumps({"assignments": [[a[k] for k in FIELDS] for a in rows]})


def test_c1_scenarios_and_ground_truth():
    assert [s["id"] for s in SCENARIOS] == ["S1", "S2", "S3", "S4", "S5", "S6"]
    assert [ground_truth(s)["feasible"] for s in SCENARIOS] == [True] * 5 + [False]
    assert any(u["skill"] == "forklift" for u in ground_truth(BY_ID["S6"])["uncovered"])


@pytest.mark.parametrize("method", ["csp", "cpsat"])
def test_c2_solvers_handle_every_scenario_and_keep_the_past(method):
    for sc in SCENARIOS:
        r = run_scenario(sc, method, timed_runs=1)
        assert r["correct"], (sc["id"], r)
        assert r["past_changed"] in (0, None)
        if r["feasible"]:
            assert r["violation_count"] == 0 and r["coverage"] == 1.0


def test_c3_cpsat_changes_less_and_explains_the_gap():
    for sid in ("S3", "S4", "S5"):
        csp = run_scenario(BY_ID[sid], "csp", timed_runs=1)
        cp = run_scenario(BY_ID[sid], "cpsat", timed_runs=1)
        assert 0 < cp["changes"] <= csp["changes"]
    assert run_scenario(BY_ID["S6"], "cpsat", timed_runs=1)["explains"] is True
    assert run_scenario(BY_ID["S6"], "csp", timed_runs=1)["explains"] is False


def test_c4_llm_only_that_ignores_the_absence_is_wrong():
    client = FakeClient([iter([_Chunk(baseline_answer())])])  # streamed
    r = run_scenario(BY_ID["S3"], "llm_only", client=client, model="fake")
    assert r["correct"] is False and r["violations_by_rule"] == {"availability": 1}
    assert r["requests"] == 1 and "Manager's message: נטע קליין" in client.requests[0][
        "messages"][0]["content"]
    assert client.requests[0]["stream"] is True


def test_c5_llm_only_never_reports_that_no_schedule_exists():
    client = FakeClient([iter([_Chunk(baseline_answer())])])  # streamed
    r = run_scenario(BY_ID["S6"], "llm_only", client=client, model="fake")
    assert r["feasible"] is False and r["reported_infeasible"] is False and not r["correct"]


def test_c6_agent_with_tools_repairs_and_explains():
    client = FakeClient([
        _completion(tool_calls=[("update_availability", {"employee": "נטע קליין",
                                 "date": "2027-01-06", "shift": "morning", "available": False})]),
        _completion(tool_calls=[("solve_schedule", {"week_start": "2027-01-03"})]),
        _completion(content="שיבצתי מלגזן אחר במקום נטע קליין."),
    ])
    r = run_scenario(BY_ID["S3"], "agent", client=client, model="fake")
    assert r["correct"] and r["requests"] == 3 and r["changes"] >= 1 and r["past_changed"] == 0
    assert "Today is 2027-01-06" in client.requests[0]["messages"][0]["content"]
    client = FakeClient([
        _completion(tool_calls=[("update_availability", {"employee": "דנה כהן",
                                 "date": "2027-01-08", "available": False})]),
        _completion(tool_calls=[("solve_schedule", {"week_start": "2027-01-03"})]),
        _completion(content="אין סידור תקין: חסר מלגזן ביום שישי. אפשר לבקש מאלון רוזן."),
    ])
    r = run_scenario(BY_ID["S6"], "agent", client=client, model="fake")
    assert r["correct"] and r["reported_infeasible"] and r["explains"]


def test_c7_agent_that_only_talks_is_wrong():
    client = FakeClient([_completion(content="טופל.")])
    r = run_scenario(BY_ID["S3"], "agent", client=client, model="fake")
    assert r["correct"] is False and r["status"] == "no_solve"
    assert r["violations_by_rule"] == {"availability": 1}


def test_c8_import_llm_only_runs():
    records = [{"week_start": "2027-01-03", "status": "invalid", "seconds": 600.0,
                "assignments": json.loads(baseline_answer())["assignments"]}]
    records[0]["assignments"] = [dict(zip(FIELDS, a, strict=True))
                                 for a in records[0]["assignments"]]
    out = import_llm_only(records)
    assert [r["scenario"] for r in out] == ["S1"]  # no record for week 2
    assert out[0]["correct"] is True and out[0]["imported_from"].endswith("runs.jsonl")


def test_c9_resume_table_and_chart(tmp_path):
    run("cpsat", SCENARIOS[:2], runs_dir=tmp_path, timed_runs=1)
    run("cpsat", SCENARIOS[:3], runs_dir=tmp_path, timed_runs=1)  # S1, S2 skipped
    assert len((tmp_path / "cpsat.jsonl").read_text().splitlines()) == 3
    client = FakeClient([_completion(content="טופל.")])
    run("agent", [BY_ID["S3"]], runs_dir=tmp_path, client=client, model="fake")
    runs = load_runs(tmp_path)
    md = to_markdown(runs)
    assert "| CP-SAT tool alone | 3/3 |" in md and "| Agent (LLM + tools) | 0/1 |" in md
    svg = svg_chart(runs)
    assert svg.count("<title>") == 4 + 2  # four markers + two legend entries
    assert 'fill="#ffffff" stroke="#f2a600"' in svg  # the wrong agent result is hollow


def test_c10_invalid_input():
    with pytest.raises(ValueError, match="unknown method"):
        run_scenario(SCENARIOS[0], "magic")
    with pytest.raises(ValueError, match="needs a client"):
        run_scenario(SCENARIOS[0], "agent")
