"""Undoing a change, and keeping what already happened (red-team findings 5, 6, 9)."""

import json

import pytest

from tools.availability import update_availability
from tools.data import SHIFTS, week_dates
from tools.registry import TOOL_SCHEMAS, call_tool
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import validate_schedule

W1, W2 = "2027-01-03", "2027-01-10"
DAYS = week_dates(W1)


@pytest.fixture
def state():
    return SchedulingState.fresh()


def rows(state, week=W1):
    return sorted((a["date"], a["shift"], a["skill"], a["employee_id"])
                  for a in state.current[week])


def scheduled_employees(state):
    return sorted({a["employee_id"] for a in state.current[W1]})


@pytest.mark.parametrize("n", range(0, 22, 3))
def test_cancelling_an_absence_restores_schedule_and_availability(state, n):
    people = scheduled_employees(state)
    eid = people[n % len(people)]
    day = next(a["date"] for a in state.current[W1] if a["employee_id"] == eid)
    before = rows(state)
    open_before = {s: state.is_available(eid, day, s) for s in SHIFTS}
    update_availability(state, eid, day, False, shift="all")
    solved = solve_schedule(state, W1)["status"] == "ok"  # E01's absence has no solution
    assert (rows(state) != before) == solved
    out = update_availability(state, eid, day, True, shift="all")
    assert out["cancelled_absence"] == SHIFTS and out["next_step"]
    result = solve_schedule(state, W1)
    assert {s: state.is_available(eid, day, s) for s in SHIFTS} == open_before
    assert rows(state) == before
    assert result["identical_to_approved"] is True and result["changes_vs_approved"] == []


def test_cancelling_one_absence_keeps_the_other(state):
    update_availability(state, "E19", DAYS[3], False)
    update_availability(state, "E16", DAYS[4], False)
    solve_schedule(state, W1)
    update_availability(state, "E19", DAYS[3], True)
    result = solve_schedule(state, W1)
    assert not any(state.is_available("E16", DAYS[4], s) for s in SHIFTS)
    assert result["identical_to_approved"] is False
    moved = {p for c in result["changes_vs_approved"] for p in c["out"] + c["in"]}
    assert any("(E16)" in p for p in moved)
    assert validate_schedule(state, W1)["valid"]


def test_closed_shifts_are_reported_not_opened_and_can_still_be_opened(state):
    eid, day, closed = next(
        (e, d, s) for e in scheduled_employees(state) for d in DAYS for s in SHIFTS
        if not state.is_available(e, d, s) and any(state.is_available(e, d, x) for x in SHIFTS))
    update_availability(state, eid, day, False)
    out = update_availability(state, eid, day, True)
    assert closed in out["still_unavailable"]
    update_availability(state, eid, day, True, shift=closed)  # the user says so explicitly
    assert state.is_available(eid, day, closed)


def free_pin(state):
    """Someone available for a slot they do not work, on a day with no shift, that is solvable."""
    busy = {(a["employee_id"], a["date"]) for a in state.current[W1]}
    for e in scheduled_employees(state):
        for d in DAYS:
            if (e, d) not in busy and state.is_available(e, d, "evening"):
                pin = {"employee_id": e, "date": d, "shift": "evening"}
                trial = SchedulingState.fresh()
                if solve_schedule(trial, W1, pins=[pin])["status"] == "ok":
                    yield pin


def test_undoing_a_pinned_shift(state):
    before, pin = rows(state), next(free_pin(state))
    result = solve_schedule(state, W1, pins=[pin])
    assert result["identical_to_approved"] is False and rows(state) != before
    result = call_tool(state, "solve_schedule", {"week_start": W1, "restore_approved": True})
    assert result["identical_to_approved"] is True and rows(state) == before
    assert state.pins[W1] == []


def test_a_pin_survives_a_later_change(state):
    pin = next(free_pin(state))
    solve_schedule(state, W1, pins=[pin])
    other = next(a for a in state.current[W1] if a["employee_id"] != pin["employee_id"])
    update_availability(state, other["employee_id"], other["date"], False)
    update_availability(state, other["employee_id"], other["date"], True)
    result = solve_schedule(state, W1)  # goes back toward the approved schedule, pin kept
    assert "dropped_pins" not in result
    assert any(all(a[k] == pin[k] for k in pin) for a in state.current[W1])


def test_a_pin_that_cannot_hold_any_more_is_reported(state):
    pin = next(free_pin(state))
    solve_schedule(state, W1, pins=[pin])
    update_availability(state, pin["employee_id"], pin["date"], False)
    result = solve_schedule(state, W1)
    assert result["status"] == "ok"
    assert [p["employee_id"] for p in result["dropped_pins"]] == [pin["employee_id"]]
    assert state.pins[W1] == []


# ---- history -------------------------------------------------------------------------------

def test_an_absence_in_the_past_does_not_make_the_plan_invalid(state):
    state.today = DAYS[3]
    a = next(a for a in state.current[W1] if a["date"] == DAYS[0])
    out = update_availability(state, a["employee_id"], DAYS[0], False, shift=a["shift"])
    assert out["already_happened"] == [a["shift"]] and out["next_step"] is None
    check = validate_schedule(state, W1)
    assert check["valid"] is True and check["violations"] == []
    assert check["past_violations"][0]["employee_id"] == a["employee_id"]


def test_an_absence_from_today_on_is_still_a_violation(state):
    state.today = DAYS[3]
    a = next(a for a in state.current[W1] if a["date"] == DAYS[3])
    update_availability(state, a["employee_id"], DAYS[3], False)
    check = validate_schedule(state, W1)
    assert check["valid"] is False and "past_violations" not in check


@pytest.mark.parametrize("extra", [{"freeze_before": W1}, {"freeze_shift": "morning"},
                                   {"fairness_weight": 0}, {"time_limit_s": 0.0}])
def test_the_model_cannot_send_hidden_arguments(state, extra):
    state.today, before = DAYS[4], rows(state)
    result = call_tool(state, "solve_schedule", json.dumps({"week_start": W1, **extra}))
    assert next(iter(extra)) in result["error"]
    assert rows(state) == before and state.previous == {}


def test_unknown_pin_fields_and_non_object_arguments_are_errors(state):
    pin = {"employee_id": "E01", "date": DAYS[2], "shift": "morning", "skill": "picker"}
    assert "pins.skill" in call_tool(state, "solve_schedule",
                                     {"week_start": W1, "pins": [pin]})["error"]
    assert "error" in call_tool(state, "solve_schedule", {"week_start": W1, "pins": ["E01"]})
    assert "error" in call_tool(state, "get_week", "[]")


def test_every_schema_argument_is_accepted(state):
    sample = {"week_start": W1, "employee": "E01", "date": DAYS[2], "shift": "morning",
              "available": True, "pins": [], "restore_approved": False}
    for tool in TOOL_SCHEMAS:
        f = tool["function"]
        args = {k: sample[k] for k in f["parameters"]["properties"]}
        assert "error" not in call_tool(state, f["name"], args), f["name"]
