"""Disruption questions: the eval set mid-week (tests/CASES.md DQ1-DQ7). No network.

Red stage: EMPTY_IMPL=eval.grading:grade pytest tests/test_disruption.py
"""

from eval import run_eval
from eval.grading import Step, grade, load_questions
from tests.test_agent_loop import FakeClient, _completion
from tests.test_eval_grading import oracle_calls, replay
from tools.registry import call_tool

Q = {q["id"]: q for q in load_questions()}
DISRUPTION = [q for q in Q.values() if q["category"] == "disruption"]
CFG = run_eval.load_config()
CHOICE = CFG.models[0]


def test_dq1_six_to_ten_mid_week_questions():
    assert 6 <= len(DISRUPTION) <= 10
    assert all(q["today"] > "2027-01-03" for q in DISRUPTION)  # each one happens mid-week
    assert sum(q["checks"].get("solve_status") == "infeasible" for q in DISRUPTION) >= 1


def test_dq2_sick_to_the_end_of_the_week_needs_every_day_marked():
    """The failure seen in the Monte Carlo run (seed 9): only the first day was marked."""
    q = Q["D02"]
    first_day_only = [c for c in oracle_calls(q) if c[0] != "update_availability"
                      or c[1]["date"] == q["today"]]
    state, steps = replay(first_day_only, q["today"])
    ok, failed = grade(q, state, steps, q["oracle"][0]["answer"])
    assert not ok and any(f.startswith("override:E03/2027-01-07") for f in failed)


def test_dq3_update_without_repair_fails():
    q = Q["D01"]
    state, steps = replay(oracle_calls(q)[:1], q["today"])
    ok, failed = grade(q, state, steps, q["oracle"][0]["answer"])
    assert not ok and "called:solve_schedule" in failed and "valid_from_today:2027-01-03" in failed


def test_dq4_changing_a_past_day_fails():
    q = Q["D01"]
    state, steps = replay(oracle_calls(q), q["today"])
    monday = next(a for a in state.current["2027-01-03"] if a["date"] == "2027-01-04")
    monday["employee_id"] = "E22" if monday["employee_id"] != "E22" else "E20"
    ok, failed = grade(q, state, steps, q["oracle"][0]["answer"])
    assert not ok and "past_unchanged" in failed


def test_dq5_a_violation_on_a_past_day_is_not_judged():
    q = Q["D01"]
    state, steps = replay(oracle_calls(q), q["today"])
    monday = next(a for a in state.current["2027-01-03"] if a["date"] == "2027-01-04")
    # reported sick for Monday after the fact: Monday now breaks availability, but it happened
    steps.append(Step("update_availability", {}, call_tool(
        state, "update_availability",
        {"employee": monday["employee_id"], "date": "2027-01-04", "available": False})))
    ok, failed = grade({**q, "checks": {"valid_from_today": "2027-01-03"}}, state, steps, "x")
    assert ok, failed
    ok, failed = grade({**q, "checks": {"valid_week": "2027-01-03"}}, state, steps, "x")
    assert not ok  # the whole-week check does see it


def test_dq6_the_runner_uses_the_question_day():
    q = Q["D01"]
    client = FakeClient([
        _completion(tool_calls=[("update_availability", {
            "employee": "נטע קליין", "date": q["today"], "shift": "morning", "available": False})]),
        _completion(tool_calls=[("solve_schedule", {"week_start": "2027-01-03"})]),
        _completion(tool_calls=[("validate_schedule", {"week_start": "2027-01-03"})]),
        _completion("עדכנתי ושיבצתי מלגזן אחר."),
    ])
    rec = run_eval.to_record(q, 1, CHOICE, run_eval.run_question(client, CHOICE, CFG, q))
    assert f"Today is {q['today']}" in client.requests[0]["messages"][0]["content"]
    assert rec["correct"] is True, rec["failed"]
    assert rec["tool_calls"][1]["status"] == "ok"


def test_dq7_report_groups_disruption_with_the_edge_cases():
    from eval.report import FAILURE_CLASSES, QUESTION_TYPES, failure_class

    assert "disruption" in QUESTION_TYPES["edge"]
    rec = {"correct": False, "failed": ["past_unchanged"], "error_kind": None}
    assert failure_class(rec) == "wrong_state"
    assert any("valid_from_today:" in prefixes for _, _, prefixes in FAILURE_CLASSES)


def test_dq8_late_call_off_the_day_freeze_would_rewrite_the_morning():
    # D09 replayed without the shift cut: the solver moves Dana from the morning she already
    # worked to the evening, and the grader catches it. With the cut it passes (oracle test).
    q = Q["D09"]
    state, steps = replay(oracle_calls(q), q["today"])  # now_shift missing = day freeze
    ok, failed = grade(q, state, steps, q["oracle"][-1]["answer"])
    assert not ok and failed == ["past_unchanged"]
    state, steps = replay(oracle_calls(q), q["today"], q["now_shift"])
    assert grade(q, state, steps, q["oracle"][-1]["answer"])[0]


def test_dq9_runner_tells_the_model_the_next_shift(monkeypatch):
    q = Q["D10"]
    seen = {}
    real = run_eval.build_system_prompt
    monkeypatch.setattr(run_eval, "build_system_prompt",
                        lambda *a: seen.setdefault("prompt", real(*a)))
    monkeypatch.setattr(run_eval, "run_agent", lambda *a, **k: (_Done(), []))
    raw = run_eval.run_question(None, CHOICE, CFG, q)
    assert "just before the night shift" in seen["prompt"]
    assert raw["state"].now_shift == "night" and raw["state"].today == "2027-01-06"


class _Done:
    ok, requests, steps, answer = True, 0, [], "x"
