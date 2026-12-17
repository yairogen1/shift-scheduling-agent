"""Classic CSP baseline (backtracking search). Cases K1-K9 in tests/CASES.md.

Red stage: EMPTY_IMPL=baselines.csp_backtracking:solve_csp pytest tests/test_csp_backtracking.py
"""

from collections import defaultdict

import pytest

from baselines.csp_backtracking import ShiftCSP, solve_csp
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
    assert result["heuristics"] == {"mrv": mrv, "forward_checking": fc, "lcv": lcv,
                                    "arc_consistency": False}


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


# ---- package 4: arc consistency (AC-3) and the ablation table -----------------------------

@pytest.mark.parametrize("week", [WEEK, NEXT_WEEK])
def test_k10_ac3_with_mrv_and_lcv_solves_both_weeks(state, week):
    result = solve_csp(state, week, arc_consistency=True)
    assert result["status"] == "ok"
    assert check_schedule(state, week, result["assignments"]) == []
    assert result["heuristics"]["arc_consistency"] is True


def test_k11_ac3_reports_friday_without_dana_as_infeasible(state):
    update_availability(state, "E01", FRIDAY, False)
    assert solve_csp(state, WEEK, arc_consistency=True)["status"] == "infeasible"


def test_k12_ac3_alone_is_valid_or_times_out(state):
    result = solve_csp(state, WEEK, mrv=False, lcv=False, forward_checking=False,
                       arc_consistency=True, time_limit_s=5)
    assert result["status"] in ("ok", "timeout")
    if result["status"] == "ok":
        assert check_schedule(state, WEEK, result["assignments"]) == []


def test_k13_filtering_is_sound_and_ac3_is_stronger_than_forward_checking(state):
    """Oracle from the theory (lesson 4), not from the code: given a full solution S,
    (1) filtering never removes a value of S while the assigned variables agree with S
    (soundness); (2) arc consistency keeps a subset of what forward checking keeps."""
    csp = ShiftCSP(state, WEEK)
    found = solve_csp(SchedulingState.fresh(), WEEK)["assignments"]
    by_slot = defaultdict(list)
    for a in found:
        by_slot[(a["date"], a["shift"], a["skill"])].append(a["employee_id"])
    solution = {(d, sh, sk, k): eid for (d, sh, sk), ids in by_slot.items()
                for k, eid in enumerate(sorted(ids))}
    start = csp.ac3(csp.domains)
    assert all(solution[v] in start[v] for v in csp.variables)
    strictly_stronger = False
    for prefix in (1, 10, 40, 80):
        fc, ac, load, assigned = csp.domains, csp.domains, defaultdict(int), set()
        for v in csp.variables[:prefix]:
            fc = csp.forward_check(fc, v, solution[v], load, assigned)
            ac = csp.maintain_arc_consistency(ac, v, solution[v], load, assigned)
            assert fc is not None and ac is not None
            load[solution[v]] += 1
            assigned.add(v)
        for u in csp.variables:
            if u not in assigned:
                assert solution[u] in ac[u] and solution[u] in fc[u]
                assert set(ac[u]) <= set(fc[u])
                strictly_stronger |= len(ac[u]) < len(fc[u])
    assert strictly_stronger, "AC-3 never removed more than forward checking: test is vacuous"


def test_k14_ablation_table():
    from scripts.csp_ablation import CONFIGS, SCENARIOS, run_ablation, to_markdown

    configs = [CONFIGS[0], CONFIGS[-1]]  # plain backtracking and everything on
    rows = run_ablation(time_limit_s=1, configs=configs, scenarios=SCENARIOS[:1])
    assert [r["config"] for r in rows] == [c[0] for c in configs]
    assert rows[-1]["status"] == "ok"
    assert all({"steps", "backtracks", "dead_ends", "seconds", "status"} <= set(r) for r in rows)
    table = to_markdown(rows, time_limit_s=1)
    assert all(c[0] in table for c in configs)


# ---- mid-week repair (freeze_before), used by the week simulation (sim/run_week.py) ----------
WED = "2027-01-06"


def test_k15_freeze_keeps_past_days_and_the_week_stays_valid(state):
    sick = next(a for a in state.current[WEEK] if a["date"] == WED)["employee_id"]
    for day in ("2027-01-06", "2027-01-07", "2027-01-08", "2027-01-09"):
        update_availability(state, sick, day, False)
    result = solve_csp(state, WEEK, freeze_before=WED)
    assert result["status"] == "ok"
    past = lambda rows: sorted((a["date"], a["shift"], a["skill"], a["employee_id"])  # noqa: E731
                               for a in rows if a["date"] < WED)
    assert past(result["assignments"]) == past(state.current[WEEK])
    assert not any(a["employee_id"] == sick and a["date"] >= WED for a in result["assignments"])
    # the whole week, frozen days included: weekly maximum and rest rule hold across the freeze
    assert check_schedule(state, WEEK, result["assignments"]) == []
    assert result["variables"] < 94  # only the days from Wednesday on are searched


def test_k16_rest_rule_from_the_last_frozen_night(state):
    tue_night = {a["employee_id"] for a in state.current[WEEK]
                 if a["date"] == "2027-01-05" and a["shift"] == "night"}
    for eid in tue_night:
        update_availability(state, eid, WED, True, "morning")
    result = solve_csp(state, WEEK, freeze_before=WED)
    assert result["status"] == "ok"
    assert not {a["employee_id"] for a in result["assignments"]
                if a["date"] == WED and a["shift"] == "morning"} & tue_night


def test_k17_freeze_defaults_to_today_and_rejects_bad_dates(state):
    state.today = WED
    assert solve_csp(state, WEEK)["variables"] == solve_csp(state, WEEK, freeze_before=WED)[
        "variables"] < 94
    assert "nothing left to plan" in solve_csp(state, WEEK, freeze_before="2027-01-10")["error"]
    assert "ISO date" in solve_csp(state, WEEK, freeze_before="Wednesday")["error"]
