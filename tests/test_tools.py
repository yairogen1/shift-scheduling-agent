import pytest

from tools.availability import get_week, update_availability
from tools.registry import TOOL_SCHEMAS, call_tool
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import check_schedule, validate_schedule

WEEK = "2027-01-03"
FRIDAY = "2027-01-08"


@pytest.fixture
def state():
    return SchedulingState.fresh()


def test_baseline_is_valid(state):
    assert validate_schedule(state, WEEK)["valid"]


@pytest.mark.parametrize("week", [WEEK, "2027-01-10"])
def test_solver_output_passes_validation(state, week):
    result = solve_schedule(state, week)
    assert result["status"] == "ok"
    assert check_schedule(state, week, state.current[week]) == []


def test_unavailable_employee_is_removed(state):
    eid, day, shift = next((a["employee_id"], a["date"], a["shift"]) for a in state.current[WEEK])
    update_availability(state, eid, day, False, shift)
    assert solve_schedule(state, WEEK)["status"] == "ok"
    assert not any(a["employee_id"] == eid and a["date"] == day and a["shift"] == shift
                   for a in state.current[WEEK])
    assert validate_schedule(state, WEEK)["valid"]


def test_resolve_keeps_schedule_stable(state):
    """One person out for one shift should change only a handful of assignments."""
    eid, day, shift = next((a["employee_id"], a["date"], a["shift"]) for a in state.current[WEEK])
    update_availability(state, eid, day, False, shift)
    changes = solve_schedule(state, WEEK)["changes_vs_previous"]
    assert len(changes["removed"]) <= 6


def test_friday_forklift_shortage_is_infeasible(state):
    before = list(state.current[WEEK])
    update_availability(state, "דנה כהן", FRIDAY, False)
    result = solve_schedule(state, WEEK)
    assert result["status"] == "infeasible"
    gap = result["uncovered"][0]
    assert gap["date"] == FRIDAY and gap["skill"] == "forklift"
    assert any(c["employee_id"] == "E01" and c["reason"] == "not available"
               for c in gap["candidates_not_used"])
    # an infeasible solve must not replace the current schedule
    assert state.current[WEEK] == before


def test_ambiguous_name_returns_candidates(state):
    result = update_availability(state, "יוסי", "2027-01-05", False)
    assert result["error"] == "ambiguous_name"
    assert {c["employee_id"] for c in result["candidates"]} == {"E02", "E03"}


def test_unknown_employee_and_bad_week(state):
    assert "error" in update_availability(state, "פלוני", "2027-01-05", False)
    assert "error" in solve_schedule(state, "2030-01-06")
    assert "error" in get_week(state, WEEK, shift="noon")


def test_pin_that_breaks_rest_rule_is_infeasible(state):
    # find an employee available on some night and on the next morning
    days = [f"2027-01-0{d}" for d in range(3, 10)]
    for eid in state.dataset.employees.employee_id:
        for d1, d2 in zip(days, days[1:], strict=False):
            if state.is_available(eid, d1, "night") and state.is_available(eid, d2, "morning"):
                pins = [{"employee_id": eid, "date": d1, "shift": "night"},
                        {"employee_id": eid, "date": d2, "shift": "morning"}]
                assert solve_schedule(state, WEEK, pins=pins)["status"] == "infeasible"
                return
    pytest.skip("no employee available night+next morning in the data")


def test_validator_catches_each_rule(state):
    good = list(state.current[WEEK])
    first = good[0]
    dup = {**first, "shift": "evening" if first["shift"] != "evening" else "morning"}
    rules = {v["rule"] for v in check_schedule(state, WEEK, good + [dup])}
    assert "one_shift_per_day" in rules
    rules = {v["rule"] for v in check_schedule(state, WEEK, good[1:])}
    assert "coverage" in rules
    wrong_skill = {**first, "employee_id": "E05"}  # supervisor only
    if first["skill"] != "supervisor":
        rules = {v["rule"] for v in check_schedule(state, WEEK, [wrong_skill] + good[1:])}
        assert "skill" in rules


def test_registry_never_raises(state):
    assert len(TOOL_SCHEMAS) == 4
    assert "error" in call_tool(state, "no_such_tool", {})
    assert "error" in call_tool(state, "solve_schedule", "{not json")
    assert "error" in call_tool(state, "solve_schedule", {"wrong_arg": 1})
    assert call_tool(state, "validate_schedule", '{"week_start": "2027-01-03"}')["valid"]


@pytest.mark.parametrize("typo, eid", [("דנה כהנ", "E01"), ("איתי דאהן", "E10"),
                                       ("נטע קלין", "E19"), ("יוסי לווי", "E03")])
def test_clear_typo_is_resolved_and_flagged(state, typo, eid):
    result = update_availability(state, typo, "2027-01-06", False, "morning")
    assert result["employee_id"] == eid and typo in result["name_note"]
    assert state.overrides[(eid, "2027-01-06", "morning")] is False
    week = get_week(state, WEEK, employee=typo)
    assert week["employee"]["employee_id"] == eid and "name_note" in week


def test_unclear_typo_asks_instead_of_guessing(state):
    # "יוסי כהנ" is close to יוסי כהן but also to יוסי לוי: must not be auto-picked
    # unless it clearly wins; either way it must never pick יוסי לוי.
    result = update_availability(state, "יוסי כהנ", "2027-01-06", False)
    assert result.get("employee_id") in (None, "E02")
    state.overrides.clear()
    # a weak match (0.67) only suggests, and writes nothing
    result = update_availability(state, "דני", "2027-01-06", False)
    assert result["error"] == "unknown_name"
    assert "E01" in {c["employee_id"] for c in result["did_you_mean"]}
    assert not state.overrides


def test_first_name_typo_is_resolved(state):
    assert update_availability(state, "נעה", "2027-01-06", False)["employee_id"] == "E05"


def test_no_suggestion_for_unrelated_text(state):
    result = update_availability(state, "ברצלונה", "2027-01-06", False)
    assert result == {"error": "no employee matches 'ברצלונה'"}


def _night_spread(state, week):
    from collections import Counter

    from tools.data import week_dates
    capable = [e for e in state.dataset.employees["employee_id"]
               if any(state.is_available(e, d, "night") for d in week_dates(week))]
    n = Counter(a["employee_id"] for a in state.current[week] if a["shift"] == "night")
    vals = [n.get(e, 0) for e in capable]
    return max(vals) - min(vals)


def test_fairness_spreads_night_shifts():
    """From scratch, the fairness term keeps night shifts within 1 of each other."""
    week = "2027-01-10"
    fair, unfair = SchedulingState.fresh(), SchedulingState.fresh()
    fair.current[week], unfair.current[week] = [], []
    r_fair = solve_schedule(fair, week)
    r_unfair = solve_schedule(unfair, week, fairness_weight=0)
    assert r_fair["status"] == r_unfair["status"] == "ok"
    assert check_schedule(fair, week, fair.current[week]) == []
    assert r_fair["night_shift_spread"] == _night_spread(fair, week) <= 1
    assert _night_spread(unfair, week) >= _night_spread(fair, week)
