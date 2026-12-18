"""Mid-week changes: days before "today" are history and must not change (tests/CASES.md F1-F11).

Red stage: EMPTY_IMPL=tools.solver:solve_schedule pytest tests/test_freeze.py
"""

import pytest

from tools.availability import update_availability
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import check_schedule

WEEK = "2027-01-03"
DAYS = [f"2027-01-0{d}" for d in range(3, 10)]  # Sunday..Saturday
SUN, MON, TUE, WED, THU, FRI, SAT = DAYS


@pytest.fixture
def state():
    return SchedulingState.fresh()


def on(assignments, *days):
    return sorted((a["date"], a["shift"], a["skill"], a["employee_id"])
                  for a in assignments if a["date"] in days)


def wednesday_forklift(state):
    return next(a["employee_id"] for a in state.current[WEEK]
                if a["date"] == WED and a["skill"] == "forklift" and a["shift"] == "morning")


def put_in_current(state, eid, day, shift, skill="picker"):
    state.overrides[(eid, day, shift)] = True
    state.current[WEEK] = [a for a in state.current[WEEK]
                           if not (a["employee_id"] == eid and a["date"] == day)]
    state.current[WEEK].append({"employee_id": eid, "date": day, "shift": shift, "skill": skill})


def test_f1_absence_on_wednesday_keeps_sunday_to_tuesday(state):
    before = on(state.current[WEEK], SUN, MON, TUE)
    update_availability(state, wednesday_forklift(state), WED, False)
    result = solve_schedule(state, WEEK, freeze_before=WED)
    assert result["status"] == "ok"
    assert result["frozen_days"] == [SUN, MON, TUE]
    assert on(state.current[WEEK], SUN, MON, TUE) == before


def test_f2_no_change_is_dated_before_the_freeze(state):
    update_availability(state, wednesday_forklift(state), WED, False)
    changes = solve_schedule(state, WEEK, freeze_before=WED)["changes_vs_previous"]
    assert changes["removed"], "the absent worker must be removed"
    assert all(c["date"] >= WED for c in changes["added"] + changes["removed"])


def test_f3_freeze_on_the_first_day_is_no_freeze():
    # CP-SAT runs 8 workers in parallel, so two solves may return different schedules of
    # equal cost. "Same as no freeze" therefore means the same cost, not the same rows.
    a, b = SchedulingState.fresh(), SchedulingState.fresh()
    for s in (a, b):
        update_availability(s, wednesday_forklift(s), WED, False)
    before = on(a.current[WEEK], *DAYS)
    plain = solve_schedule(a, WEEK)
    result = solve_schedule(b, WEEK, freeze_before=SUN)
    assert result["status"] == plain["status"] == "ok"
    assert result["frozen_days"] == []
    assert check_schedule(b, WEEK, b.current[WEEK]) == []
    changes = [len(set(before) ^ set(on(s.current[WEEK], *DAYS))) for s in (a, b)]
    assert changes[0] == changes[1]
    assert result["night_shift_spread"] == plain["night_shift_spread"]


def test_f4_freeze_on_saturday_only_saturday_can_change(state):
    before = on(state.current[WEEK], *DAYS[:6])
    result = solve_schedule(state, WEEK, freeze_before=SAT)
    assert result["status"] == "ok"
    assert on(state.current[WEEK], *DAYS[:6]) == before


def test_f5_freeze_after_the_week_leaves_nothing_to_plan(state):
    result = solve_schedule(state, WEEK, freeze_before="2027-01-10")
    assert "nothing left to plan" in result["error"]


def test_f6_freeze_date_not_iso(state):
    assert "freeze_before" in solve_schedule(state, WEEK, freeze_before="Wednesday")["error"]


def test_f7_pin_on_a_frozen_day(state):
    pins = [{"employee_id": "E01", "date": MON, "shift": "morning"}]
    assert "frozen" in solve_schedule(state, WEEK, pins=pins, freeze_before=WED)["error"]


def test_f8_frozen_shifts_count_toward_the_weekly_maximum(state):
    for day in (SUN, MON, TUE, WED, THU):  # E01 (max 5) already worked 5 days
        put_in_current(state, "E01", day, "morning")
    state.overrides[("E01", FRI, "evening")] = True
    pins = [{"employee_id": "E01", "date": FRI, "shift": "evening"}]
    assert solve_schedule(state, WEEK, pins=pins, freeze_before=FRI)["status"] == "infeasible"


def test_f9_frozen_night_blocks_the_next_morning(state):
    put_in_current(state, "E01", TUE, "night")
    state.overrides[("E01", WED, "morning")] = True
    pins = [{"employee_id": "E01", "date": WED, "shift": "morning"}]
    assert solve_schedule(state, WEEK, pins=pins, freeze_before=WED)["status"] == "infeasible"


def test_f10_state_today_is_the_default_freeze(state):
    state.today = WED
    before = on(state.current[WEEK], SUN, MON, TUE)
    update_availability(state, wednesday_forklift(state), WED, False)
    result = solve_schedule(state, WEEK)
    assert result["frozen_days"] == [SUN, MON, TUE]
    assert on(state.current[WEEK], SUN, MON, TUE) == before


def test_f11_unavailability_reported_for_a_past_day_keeps_history(state):
    worked_monday = next(a for a in state.current[WEEK] if a["date"] == MON)
    update_availability(state, worked_monday["employee_id"], MON, False)
    result = solve_schedule(state, WEEK, freeze_before=WED)
    assert result["status"] == "ok"
    assert worked_monday in state.current[WEEK]
    open_days = [v for v in check_schedule(state, WEEK, state.current[WEEK])
                 if v.get("date", WED) >= WED]
    assert open_days == []
