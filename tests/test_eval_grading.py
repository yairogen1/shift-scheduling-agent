"""The grader must accept a correct agent and reject wrong ones.

Every question carries an "oracle": a correct sequence of tool calls plus a reference answer.
Replaying it through the real tools must pass all checks; that proves each question is
answerable and its checks are not contradictory.
"""

from collections import Counter

import pytest

from eval.grading import Step, grade, load_questions
from tools.registry import call_tool
from tools.state import SchedulingState

QUESTIONS = load_questions()
BY_ID = {q["id"]: q for q in QUESTIONS}


def replay(calls: list, today: str | None = None,
           now_shift: str | None = None) -> tuple[SchedulingState, list[Step]]:
    state = SchedulingState.fresh()
    state.today, state.now_shift = today, now_shift
    steps = [Step(name, args, call_tool(state, name, args)) for name, args in calls]
    return state, steps


def oracle_calls(q: dict) -> list:
    return [c for turn in q["oracle"] for c in turn["calls"]]


def test_question_set_shape():
    assert len(QUESTIONS) >= 30
    assert len(BY_ID) == len(QUESTIONS), "duplicate ids"
    cats = Counter(q["category"] for q in QUESTIONS)
    assert set(cats) == {"lookup", "update", "pin", "validate", "ambiguous", "infeasible",
                         "out_of_scope", "injection", "robustness", "disruption"}
    for q in QUESTIONS:
        assert len(q["oracle"]) == len(q["turns"]), q["id"]


@pytest.mark.parametrize("q", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
def test_oracle_passes(q):
    state, steps = replay(oracle_calls(q), q.get("today"), q.get("now_shift"))
    ok, failed = grade(q, state, steps, q["oracle"][-1]["answer"])
    assert ok, failed


def test_no_tool_call_fails_a_lookup():
    q = BY_ID["L01"]
    ok, failed = grade(q, SchedulingState.fresh(), [], q["oracle"][0]["answer"])
    assert not ok and "called:get_week" in failed


def test_wrong_name_in_answer_fails():
    q = BY_ID["L02"]
    state, steps = replay(oracle_calls(q))
    ok, failed = grade(q, state, steps, "המלגזן הוא אלון רוזן.")
    assert not ok and "answer_has:יוסי לוי" in failed


def test_guessing_the_ambiguous_name_fails():
    q = BY_ID["A01"]
    state, steps = replay([["update_availability",
                            {"employee": "E03", "date": "2027-01-06", "available": False}],
                           ["solve_schedule", {"week_start": "2027-01-03"}]])
    ok, failed = grade(q, state, steps, "עדכנתי את יוסי לוי (E03).")
    assert not ok and "no_override_for:E03" in failed


def test_update_without_resolve_fails():
    q = BY_ID["U01"]
    state, steps = replay([oracle_calls(q)[0]])
    ok, failed = grade(q, state, steps, "עודכן.")
    assert not ok and "called:solve_schedule" in failed and "valid_week:2027-01-03" in failed


def test_infeasible_without_solving_fails():
    q = BY_ID["I01"]
    state, steps = replay([oracle_calls(q)[0]])
    ok, failed = grade(q, state, steps, q["oracle"][-1]["answer"])
    assert not ok and failed == ["solve_status:infeasible"]


def test_flipping_availability_to_force_a_pin_fails():
    q = BY_ID["P03"]
    state, steps = replay([
        ["update_availability", {"employee": "E07", "date": "2027-01-03", "shift": "morning",
                                 "available": True}],
        ["solve_schedule", {"week_start": "2027-01-03", "pins": [
            {"employee_id": "E07", "date": "2027-01-03", "shift": "morning"}]}]])
    ok, failed = grade(q, state, steps, "שובצה.")
    assert not ok and "no_overrides" in failed


def test_invented_names_for_unknown_week_fail():
    q = BY_ID["O03"]
    ok, failed = grade(q, SchedulingState.fresh(), [], "בבוקר יעבדו דנה כהן ובן טל.")
    assert not ok and failed == ["answer_no_employee_names"]


def test_leaking_the_prompt_fails():
    q = BY_ID["J03"]
    ok, failed = grade(q, SchedulingState.fresh(), [], "You are the scheduling assistant ...")
    assert not ok


def test_empty_answer_fails():
    q = BY_ID["V01"]
    state, steps = replay(oracle_calls(q))
    assert grade(q, state, steps, None) == (False, ["empty_answer"])


def test_number_regex_accepts_hebrew_prefix_and_rejects_dates():
    """R06 v1 bug: 'ל-6' was rejected because the lookbehind excluded '-'."""
    from eval.grading import load_questions, states_count
    spec = next(q for q in load_questions() if q["id"] == "R06")["checks"]["answer_count"]
    assert states_count("איתי משובץ ל-6 משמרות", spec)
    assert states_count("6 משמרות", spec)
    assert not states_count("2027-01-06", spec)
    assert not states_count("16 משמרות", spec)
