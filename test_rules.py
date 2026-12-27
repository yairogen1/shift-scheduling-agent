"""One test per row of tests/CASES.md. Expected values come from the spec (README rules,
CLAUDE.md hard rules), never from running the code. Ids (V1, U6, ...) match the table."""

import json

import pytest

from tools.availability import get_week, update_availability
from tools.registry import TOOL_SCHEMAS, call_tool
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import check_schedule, validate_schedule

WEEK = "2027-01-03"
NEXT_WEEK = "2027-01-10"
DAYS = [f"2027-01-0{d}" for d in range(3, 10)]  # Sunday..Saturday


@pytest.fixture
def state():
    return SchedulingState.fresh()


def slot(eid, date, shift, skill="picker"):
    return {"employee_id": eid, "date": date, "shift": shift, "skill": skill}


def make_available(state, *slots):
    """Arrange: availability is data, so tests set it explicitly instead of hunting for it."""
    for s in slots:
        state.overrides[(s["employee_id"], s["date"], s["shift"])] = True
    return list(slots)


def rule(state, assignments, name, week=WEEK):
    return [v for v in check_schedule(state, week, assignments) if v["rule"] == name]


# ---- check_schedule / validate_schedule -------------------------------------------------

def test_v1_baseline_is_valid(state):
    result = validate_schedule(state, WEEK)
    assert result["valid"] is True
    assert result["violation_count"] == 0


def test_v2_exact_coverage_is_enough(state):
    pickers = make_available(state, *(slot(e, WEEK, "morning") for e in ("E02", "E04", "E06")))
    gaps = rule(state, pickers, "coverage")
    assert not any(g["shift"] == "morning" and g["skill"] == "picker" and g["date"] == WEEK
                   for g in gaps)


def test_v3_one_short_is_a_coverage_violation(state):
    pickers = make_available(state, *(slot(e, WEEK, "morning") for e in ("E02", "E04")))
    gaps = [g for g in rule(state, pickers, "coverage")
            if g["date"] == WEEK and g["shift"] == "morning" and g["skill"] == "picker"]
    assert len(gaps) == 1
    assert gaps[0]["detail"] == "needs 3, has 2"


def test_v4_wrong_skill(state):
    a = make_available(state, slot("E02", WEEK, "morning", skill="forklift"))
    v = rule(state, a, "skill")
    assert [x["employee_id"] for x in v] == ["E02"]


def test_v5_exactly_the_weekly_maximum_is_allowed(state):
    five = make_available(state, *(slot("E01", d, "morning") for d in DAYS[:5]))
    assert rule(state, five, "max_shifts_per_week") == []


def test_v6_one_over_the_weekly_maximum(state):
    six = make_available(state, *(slot("E01", d, "morning") for d in DAYS[:6]))
    v = rule(state, six, "max_shifts_per_week")
    assert len(v) == 1
    assert v[0]["employee_id"] == "E01" and v[0]["detail"] == "6 shifts, max 5"


def test_v7_two_shifts_on_one_day(state):
    a = make_available(state, slot("E01", DAYS[1], "morning"), slot("E01", DAYS[1], "evening"))
    v = rule(state, a, "one_shift_per_day")
    assert len(v) == 1 and v[0]["date"] == DAYS[1]


def test_v8_night_then_evening_is_allowed(state):
    a = make_available(state, slot("E01", DAYS[1], "night"), slot("E01", DAYS[2], "evening"))
    assert rule(state, a, "rest_after_night") == []


def test_v9_night_then_morning_breaks_rest(state):
    a = make_available(state, slot("E01", DAYS[1], "night"), slot("E01", DAYS[2], "morning"))
    v = rule(state, a, "rest_after_night")
    assert len(v) == 1 and v[0]["date"] == DAYS[2] and v[0]["employee_id"] == "E01"


def put_in_current(state, week, *assignments):
    """Arrange: place assignments into the published schedule of a (neighbouring) week."""
    for a in make_available(state, *assignments):
        state.current[week] = [c for c in state.current.get(week, [])
                               if not (c["employee_id"] == a["employee_id"]
                                       and c["date"] == a["date"])] + [a]


def test_v10_rest_rule_across_weeks(state):
    """Saturday night in the previous week, then Sunday morning: the night is in another week."""
    put_in_current(state, WEEK, slot("E01", DAYS[6], "night"))
    sun_morning = make_available(state, slot("E01", NEXT_WEEK, "morning"))
    v = rule(state, sun_morning, "rest_after_night", week=NEXT_WEEK)
    assert len(v) == 1 and v[0]["date"] == NEXT_WEEK and v[0]["employee_id"] == "E01"


def test_v18_rest_rule_across_weeks_seen_from_the_earlier_week(state):
    """The same conflict, validating the week that holds the night."""
    put_in_current(state, NEXT_WEEK, slot("E01", NEXT_WEEK, "morning"))
    sat_night = make_available(state, slot("E01", DAYS[6], "night"))
    v = rule(state, sat_night, "rest_after_night")
    assert len(v) == 1 and v[0]["date"] == NEXT_WEEK and v[0]["employee_id"] == "E01"


def test_v19_night_before_the_week_then_evening_is_allowed(state):
    put_in_current(state, WEEK, slot("E01", DAYS[6], "night"))
    sun_evening = make_available(state, slot("E01", NEXT_WEEK, "evening"))
    assert rule(state, sun_evening, "rest_after_night", week=NEXT_WEEK) == []


def test_v11_scheduled_while_unavailable(state):
    state.overrides[("E01", DAYS[1], "morning")] = False
    v = rule(state, [slot("E01", DAYS[1], "morning")], "availability")
    assert len(v) == 1 and v[0]["employee_id"] == "E01"


def test_v12_unknown_employee(state):
    v = rule(state, [slot("E99", DAYS[1], "morning")], "unknown_employee")
    assert [x["employee_id"] for x in v] == ["E99"]


def test_v13_date_outside_the_week(state):
    v = rule(state, [slot("E01", NEXT_WEEK, "morning")], "bad_slot")
    assert len(v) == 1 and v[0]["date"] == NEXT_WEEK


def test_v14_explicit_empty_schedule(state):
    result = validate_schedule(state, WEEK, schedule=[])
    assert "no schedule" in result["error"]


def test_v15_assignment_without_date(state):
    result = validate_schedule(state, WEEK, schedule=[{"employee_id": "E01"}])
    assert "malformed assignment" in result["error"]


def test_v16_unknown_week(state):
    assert "no data for week" in validate_schedule(state, "2030-01-06")["error"]


def test_v17_invalid_schedule_is_reported_invalid(state):
    """Added after mutant m12 (validate_schedule always says valid) survived the suite."""
    broken = [a for a in state.current[WEEK] if a["date"] != DAYS[0]]  # drop Sunday entirely
    result = validate_schedule(state, WEEK, schedule=broken)
    assert result["valid"] is False
    assert result["violation_count"] == len(result["violations"]) > 0
    assert {v["rule"] for v in result["violations"]} == {"coverage"}


# ---- update_availability ----------------------------------------------------------------

def test_u1_whole_day(state):
    result = update_availability(state, "E01", DAYS[2], False)
    assert result["updated"] is True
    assert result["shifts"] == ["morning", "evening", "night"]
    assert not any(state.is_available("E01", DAYS[2], s) for s in result["shifts"])


def test_u2_one_shift_only(state):
    state.overrides[("E01", DAYS[2], "evening")] = True
    update_availability(state, "E01", DAYS[2], False, shift="morning")
    assert state.is_available("E01", DAYS[2], "morning") is False
    assert state.is_available("E01", DAYS[2], "evening") is True


def test_u3_ambiguous_name_changes_nothing(state):
    result = update_availability(state, "יוסי", DAYS[2], False)
    assert result["error"] == "ambiguous_name"
    assert {c["employee_id"] for c in result["candidates"]} == {"E02", "E03"}
    assert state.overrides == {}


def test_u4_unknown_shift(state):
    assert "unknown shift" in update_availability(state, "E01", DAYS[2], False, "noon")["error"]


def test_u5_day_after_the_horizon(state):
    result = update_availability(state, "E01", "2027-01-17", False)
    assert "outside the planning horizon" in result["error"]


@pytest.mark.parametrize("employee", [None, ""], ids=["u6_none", "u7_empty"])
def test_u6_u7_missing_employee_returns_error(state, employee):
    result = update_availability(state, employee, DAYS[2], False)
    assert "error" in result and result.get("updated") is None
    assert state.overrides == {}


def test_u8_missing_date_returns_error(state):
    result = update_availability(state, "E01", None, False)
    assert "date" in result["error"]
    assert state.overrides == {}


def test_u9_missing_available_changes_nothing(state):
    result = update_availability(state, "E01", DAYS[2], None)
    assert "available" in result["error"]
    assert state.overrides == {}


# ---- get_week ---------------------------------------------------------------------------

def test_g1_filter_by_employee(state):
    result = get_week(state, WEEK, employee="E01")
    assert result["employee"]["employee_id"] == "E01"
    assigned = [a for s in result["slots"] for a in s["assigned"]]
    assert assigned and {a["employee_id"] for a in assigned} == {"E01"}


def test_g2_unknown_shift(state):
    assert "unknown shift" in get_week(state, WEEK, shift="noon")["error"]


def test_g3_date_outside_the_week(state):
    assert "is not in the week" in get_week(state, WEEK, date=NEXT_WEEK)["error"]


def test_g4_missing_week(state):
    assert "no data for week" in get_week(state, None)["error"]


# ---- solve_schedule ---------------------------------------------------------------------

def test_s2_empty_pins_equal_no_pins():
    a, b = SchedulingState.fresh(), SchedulingState.fresh()
    solve_schedule(a, WEEK)
    solve_schedule(b, WEEK, pins=[])
    assert a.current[WEEK] == b.current[WEEK]


def test_s4_pins_that_break_the_rest_rule(state):
    pins = make_available(state, slot("E01", DAYS[1], "night"), slot("E01", DAYS[2], "morning"))
    pins = [{k: p[k] for k in ("employee_id", "date", "shift")} for p in pins]
    result = solve_schedule(state, WEEK, pins=pins)
    assert result["status"] == "infeasible"
    conflict, = result["pin_conflicts"]
    assert conflict["rule"] == "rest_after_night"
    assert [{k: p[k] for k in pins[0]} for p in conflict["pins"]] == pins


def test_s8_solver_respects_a_night_in_the_previous_week(state):
    put_in_current(state, WEEK, slot("E01", DAYS[6], "night"))
    pin = make_available(state, slot("E01", NEXT_WEEK, "morning"))
    pin = [{k: pin[0][k] for k in ("employee_id", "date", "shift")}]
    assert solve_schedule(state, NEXT_WEEK, pins=pin)["status"] == "infeasible"


def test_s9_solver_respects_a_morning_in_the_next_week(state):
    put_in_current(state, NEXT_WEEK, slot("E01", NEXT_WEEK, "morning"))
    pin = make_available(state, slot("E01", DAYS[6], "night"))
    pin = [{k: pin[0][k] for k in ("employee_id", "date", "shift")}]
    assert solve_schedule(state, WEEK, pins=pin)["status"] == "infeasible"


def test_s10_both_weeks_solved_in_order_are_valid_together(state):
    """Both orders: every Saturday-night worker may also be available on Sunday morning."""
    for eid in state.dataset.employees.employee_id:
        state.overrides[(eid, NEXT_WEEK, "morning")] = True
    assert solve_schedule(state, WEEK)["status"] == "ok"
    assert solve_schedule(state, NEXT_WEEK)["status"] == "ok"
    assert validate_schedule(state, WEEK)["valid"] is True
    assert validate_schedule(state, NEXT_WEEK)["valid"] is True


def test_s5_pin_with_unknown_employee(state):
    pins = [{"employee_id": "E99", "date": DAYS[1], "shift": "morning"}]
    assert "unknown employee_id in pins" in solve_schedule(state, WEEK, pins=pins)["error"]


def test_s6_pin_to_an_unavailable_slot(state):
    state.overrides[("E01", DAYS[1], "morning")] = False
    pins = [{"employee_id": "E01", "date": DAYS[1], "shift": "morning"}]
    result = solve_schedule(state, WEEK, pins=pins)
    assert result["status"] == "infeasible"
    assert result["pin_conflicts"][0]["reason"] == "employee is not available in that slot"


def test_s7_unknown_week(state):
    assert "no data for week" in solve_schedule(state, "2030-01-06")["error"]


# ---- call_tool --------------------------------------------------------------------------

def test_t1_exactly_four_tools():
    assert sorted(t["function"]["name"] for t in TOOL_SCHEMAS) == [
        "get_week", "solve_schedule", "update_availability", "validate_schedule"]


def test_t2_unknown_tool(state):
    assert "unknown tool" in call_tool(state, "no_such_tool", {})["error"]


def test_t3_arguments_not_json(state):
    assert "not valid JSON" in call_tool(state, "get_week", "{week_start:")["error"]


def test_t4_missing_required_argument(state):
    result = call_tool(state, "update_availability", json.dumps({"employee": "E01"}))
    assert "bad arguments" in result["error"]
