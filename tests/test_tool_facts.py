"""What the tools hand the model, so it does not have to infer it (red-team finding 10 and the
cheap fixes: dates, pin conflicts, determinism)."""

import copy

import pytest

from tools.availability import get_week, update_availability
from tools.data import week_dates
from tools.registry import call_tool
from tools.solver import solve_schedule
from tools.state import SchedulingState

W1, W2 = "2027-01-03", "2027-01-10"
DAYS = week_dates(W1)


@pytest.fixture
def state():
    return SchedulingState.fresh()


def test_changes_by_slot_say_who_replaced_whom(state):
    a = next(a for a in state.current[W1] if a["employee_id"] == "E19")
    old = copy.deepcopy(state.current[W1])
    update_availability(state, "E19", a["date"], False)
    result = solve_schedule(state, W1)
    people = lambda rs, c: {r["employee_id"] for r in rs if all(  # noqa: E731
        r[k] == c[k] for k in ("date", "shift", "skill"))}
    ids = lambda names: {n.rsplit("(", 1)[1][:-1] for n in names}  # noqa: E731
    assert result["changes_by_slot"]
    for c in result["changes_by_slot"]:
        assert c["text"].startswith(f"{c['day']} {c['date']}, ")
        assert all(person in c["text"] for person in c["out"] + c["in"])
        was, now = people(old, c), people(state.current[W1], c)
        assert ids(c["out"]) == was - now and ids(c["in"]) == now - was


def test_counts_include_people_with_zero(state):
    totals = {t["employee_id"]: t for t in get_week(state, W1)["week_totals"]}
    assert set(totals) == set(state.dataset.employees.employee_id)
    for eid, t in totals.items():
        mine = [a for a in state.current[W1] if a["employee_id"] == eid]
        assert (t["shifts"], t["nights"]) == (
            len(mine), sum(a["shift"] == "night" for a in mine))
    assert any(t["nights"] == 0 for t in totals.values())
    load = solve_schedule(state, W1)["shifts_per_employee"]
    assert len(load) == len(totals)


def test_reporting_someone_who_was_not_scheduled_says_so(state):
    busy = {(a["employee_id"], a["date"]) for a in state.current[W1]}
    eid = next(e for e in state.dataset.employees.employee_id if (e, DAYS[2]) not in busy)
    assert "not scheduled" in update_availability(state, eid, DAYS[2], False)["note"]


@pytest.mark.parametrize("bad", ["20270105", "2027-W01-2", "05/01/2027", ""])
def test_only_iso_dates_are_accepted(state, bad):
    out = update_availability(state, "E01", bad, False)
    assert "ISO" in out["error"] and state.overrides == {}


def test_the_same_request_gives_the_same_schedule():
    seen = set()
    for _ in range(6):
        s = SchedulingState.fresh()
        update_availability(s, "E19", DAYS[3], False)
        solve_schedule(s, W1)
        solve_schedule(s, W2)
        seen.add(repr((s.current[W1], s.current[W2])))
    assert len(seen) == 1


def available_days(state, eid, shift):
    return [d for d in DAYS if state.is_available(eid, d, shift)]


def test_pin_conflict_names_the_weekly_maximum(state):
    eid = next(e.employee_id for e in state.dataset.employees.itertuples()
               if e.max_shifts_per_week < len(available_days(state, e.employee_id, "evening")))
    pins = [{"employee_id": eid, "date": d, "shift": "evening"}
            for d in available_days(state, eid, "evening")]
    result = solve_schedule(state, W1, pins=pins)
    assert result["status"] == "infeasible"
    assert "max_shifts_per_week" in {c["rule"] for c in result["pin_conflicts"]}


def test_pin_conflict_names_a_double_shift(state):
    eid, day = next((e, d) for e in state.dataset.employees.employee_id for d in DAYS
                    if state.is_available(e, d, "morning") and state.is_available(e, d, "evening"))
    pins = [{"employee_id": eid, "date": day, "shift": s} for s in ("morning", "evening")]
    rules = [c["rule"] for c in solve_schedule(state, W1, pins=pins)["pin_conflicts"]]
    assert rules == ["one_shift_per_day"]


def test_pin_conflict_names_too_many_people(state):
    sup = [e.employee_id for e in state.dataset.employees.itertuples()
           if e.skills == "supervisor" and state.is_available(e.employee_id, DAYS[2], "evening")]
    if len(sup) < 2:
        pytest.skip("the data has no two single-skill supervisors free that evening")
    pins = [{"employee_id": e, "date": DAYS[2], "shift": "evening"} for e in sup]
    rules = [c["rule"] for c in solve_schedule(state, W1, pins=pins)["pin_conflicts"]]
    assert rules == ["too_many_people"]


# ---- pins by name (red-team RT02: the model guessed another employee's id) --------------------

THU = "2027-01-07"


def pin(who):
    state = SchedulingState.fresh()
    return state, call_tool(state, "solve_schedule", {
        "week_start": W1, "pins": [{"employee_id": who, "date": THU, "shift": "evening"}]})


@pytest.mark.parametrize("who", ["הילה וקנין", "הילה", "E17", "הילה וקנינ"])
def test_a_pin_by_name_places_that_person_and_says_who(who):
    state, out = pin(who)
    assert out["status"] == "ok", out
    assert out["pinned"] == ["הילה וקנין (E17): חמישי 2027-01-07, evening"]
    assert any(a["employee_id"] == "E17" and a["date"] == THU and a["shift"] == "evening"
               for a in state.current[W1])
    assert state.pins[W1][0]["employee_id"] == "E17"
    assert ("name_note" in out) == (who == "הילה וקנינ")


@pytest.mark.parametrize("who, error", [
    ("יוסי", "ambiguous_name"),
    ("הילה וקנן", "unknown_name"),  # was corrected until 8fa9db0; see tests/test_tools.py
    ("דני כהן", "unknown_name"), ("", "unknown employee_id"), (None, "unknown employee_id"),
    (17, "unknown employee_id"), ("E99", "unknown employee_id")])
def test_an_unclear_pin_builds_nothing(who, error):
    state, out = pin(who)
    assert error in out["error"]
    assert state.current == SchedulingState.fresh().current and not state.pins.get(W1)
