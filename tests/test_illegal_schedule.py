"""get_week never returns a schedule that breaks a rule now (second review of 8fa9db0).

After an absence with no legal replacement the state keeps the last schedule, for undo. It must not
reach the model, or the tool details in the app, as the schedule in force.
"""

import copy
import json

import pytest

from tests.test_approval import (  # noqa: F401 - `client` is a fixture
    RT09,
    RT19,
    W1,
    W2,
    ask,
    call,
    can_approve,
    client,
    open_app,
    text_reply,
    tools_reply,
)
from tools.availability import get_week, update_availability
from tools.data import SHIFTS, week_dates
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import validate_schedule

CASES = pytest.mark.parametrize("absences", [RT09, RT19], ids=["RT09", "RT19"])


def no_solution(absences):
    state = SchedulingState.fresh()
    for who, day in absences:
        update_availability(state, who, day, False)
    assert solve_schedule(state, W1)["status"] == "infeasible"
    assert validate_schedule(state, W1)["valid"] is False
    return state


def every_view(state):
    """get_week with no filter and with every date, shift and employee, alone and together."""
    days, people = week_dates(W1), list(state.dataset.employees["employee_id"])
    filters = [{}, *({"date": d} for d in days), *({"shift": s} for s in SHIFTS),
               *({"employee": e} for e in people),
               *({"date": d, "shift": s} for d in days for s in SHIFTS),
               *({"date": d, "shift": s, "employee": "E01"} for d in days for s in SHIFTS)]
    return [get_week(state, W1, **f) for f in filters]


@CASES
def test_an_illegal_schedule_cannot_be_read(absences):
    state = no_solution(absences)
    kept = copy.deepcopy(state.current)
    for week in every_view(state):
        assert week["has_schedule"] is False and week["no_legal_schedule"]
        assert "week_totals" not in week
        assert all(slot["assigned"] == [] for slot in week["slots"])
    day = absences[0][1]
    out = {p["employee_id"] for p in get_week(state, W1, date=day, shift="morning")["slots"][0][
        "unavailable"]}
    assert {state.find_employees(who)[0]["employee_id"] for who, _ in absences} <= out
    assert state.current == kept  # reading hides it, the state keeps it for undo


@CASES
def test_another_week_and_back_does_not_bypass_it(absences):
    state = no_solution(absences)
    assert solve_schedule(state, W2)["status"] == "ok"
    assert get_week(state, W2)["has_schedule"] is True
    assert get_week(state, W1)["has_schedule"] is False


@CASES
def test_undo_brings_everything_back(absences):
    before = every_view(SchedulingState.fresh())
    state = no_solution(absences)
    for who, day in absences:
        update_availability(state, who, day, True)
    assert every_view(state) == before  # legal again, also before the rebuild
    assert solve_schedule(state, W1, restore_approved=True)["identical_to_approved"]
    assert every_view(state) == before


def test_a_legal_schedule_and_an_empty_week_have_no_warning():
    state = SchedulingState.fresh()
    week = get_week(state, W1)
    assert week["has_schedule"] and week["week_totals"] and "no_legal_schedule" not in week
    assert sum(len(s["assigned"]) for s in week["slots"]) == len(state.current[W1])
    empty = get_week(state, W2)
    assert empty["has_schedule"] is False and "no_legal_schedule" not in empty


def test_a_violation_in_the_past_does_not_hide_the_schedule():
    state = SchedulingState.fresh()
    state.today = "2027-01-06"
    a = next(a for a in state.current[W1] if a["date"] == W1)
    update_availability(state, a["employee_id"], W1, False)
    check = validate_schedule(state, W1)
    assert check["valid"] and check["past_violations"]
    week = get_week(state, W1)
    assert week["has_schedule"] and week["week_totals"] and "no_legal_schedule" not in week


@CASES
def test_the_follow_up_question_in_the_app_shows_no_illegal_schedule(client, absences):  # noqa: F811
    at = open_app()
    ask(at, client, "לא יכולים", tools_reply(
        *[call("update_availability", employee=e, date=d, available=False) for e, d in absences],
        call("solve_schedule", week_start=W1)), text_reply("אין פתרון."))
    day = absences[0][1]
    ask(at, client, "אז מי עובד ביום הזה בבוקר?", tools_reply(
        call("get_week", week_start=W1, date=day, shift="morning")), text_reply("אין סידור חוקי."))
    step = at.session_state.log[-1]["steps"][-1]
    assert step["name"] == "get_week" and step["result"]["has_schedule"] is False
    details = [json.loads(c.value) for c in at.code if '"has_schedule"' in c.value]
    assert len(details) == 1  # what the manager sees when opening the step
    assert details[0]["no_legal_schedule"] and details[0]["slots"][0]["assigned"] == []
    assert not can_approve(at) and at.get("download_button") == []

    ask(at, client, "בטל", tools_reply(
        *[call("update_availability", employee=e, date=d, available=True) for e, d in absences],
        call("solve_schedule", week_start=W1, restore_approved=True),
        call("get_week", week_start=W1, date=day, shift="morning")), text_reply("חזר."))
    assert at.session_state.log[-1]["steps"][-1]["result"]["slots"][0]["assigned"]
    assert len(at.get("download_button")) == 1 and at.session_state.state.is_approved(W1)
