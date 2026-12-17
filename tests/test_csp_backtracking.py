"""Classic CSP baseline (backtracking search). Cases K1-K9 in tests/CASES.md.

Red stage: EMPTY_IMPL=baselines.csp_backtracking:solve_csp pytest tests/test_csp_backtracking.py
"""

import pytest

from baselines.csp_backtracking import solve_csp
from tools.availability import update_availability
from tools.state import SchedulingState
from tools.validate import check_schedule

WEEK, NEXT_WEEK = "2027-01-03", "2027-01-10"
FRIDAY = "2027-01-08"


@pytest.fixture
def state():
    return SchedulingState.fresh()


@pytest.mark.parametrize("week", [WEEK, NEXT_WEEK])
def test_k1_both_weeks_solved_and_valid(state, week):
    result = solve_csp(state, week)
    assert result["status"] == "ok"
    assert len(result["assignments"]) == 94  # sum of required counts in the week
    assert check_schedule(state, week, result["assignments"]) == []


@pytest.mark.parametrize("mrv, fc, lcv", [(True, True, True), (True, True, False),
                                          (False, True, False), (True, False, False)])
def test_k2_every_heuristic_mix_returns_a_valid_schedule_or_times_out(state, mrv, fc, lcv):
    result = solve_csp(state, WEEK, mrv=mrv, forward_checking=fc, lcv=lcv, time_limit_s=5)
    assert result["status"] in ("ok", "timeout")
    if result["status"] == "ok":
        assert check_schedule(state, WEEK, result["assignments"]) == []
    assert result["heuristics"] == {"mrv": mrv, "forward_checking": fc, "lcv": lcv}


def test_k3_friday_without_dana_has_no_solution(state):
    update_availability(state, "E01", FRIDAY, False)
    result = solve_csp(state, WEEK)
    assert result["status"] == "infeasible"
    assert result["assignments"] == []


def test_k4_zero_time_limit_times_out(state):
    result = solve_csp(state, WEEK, time_limit_s=0)
    assert result["status"] == "timeout"
    assert result["assignments"] == []


def test_k5_availability_change_is_respected(state):
    worker = state.current[WEEK][0]
    update_availability(state, worker["employee_id"], worker["date"], False)
    result = solve_csp(state, WEEK)
    assert result["status"] == "ok"
    assert not any(a["employee_id"] == worker["employee_id"] and a["date"] == worker["date"]
                   for a in result["assignments"])


def test_k6_search_statistics(state):
    result = solve_csp(state, WEEK)
    assert result["variables"] == 94
    assert result["steps"] >= result["variables"]  # at least one step per assigned variable
    assert result["backtracks"] >= 0 and result["dead_ends"] >= 0
    assert result["seconds"] >= 0


def test_k7_unknown_week(state):
    assert "no data for week" in solve_csp(state, "2030-01-06")["error"]


def test_k8_does_not_touch_the_session_schedule(state):
    before = list(state.current[WEEK])
    solve_csp(state, WEEK)
    assert state.current[WEEK] == before


def test_k9_rest_rule_with_the_previous_week(state):
    """Everyone who works Saturday night in week 1 is blocked on Sunday morning of week 2."""
    sat_night = {a["employee_id"] for a in state.current[WEEK]
                 if a["date"] == "2027-01-09" and a["shift"] == "night"}
    for eid in sat_night:
        state.overrides[(eid, NEXT_WEEK, "morning")] = True
    result = solve_csp(state, NEXT_WEEK)
    assert result["status"] == "ok"
    sunday_morning = {a["employee_id"] for a in result["assignments"]
                      if a["date"] == NEXT_WEEK and a["shift"] == "morning"}
    assert sat_night and not (sat_night & sunday_morning)
