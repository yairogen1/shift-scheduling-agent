import copy

import pytest

from tools.availability import get_week, update_availability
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


def test_unknown_name_without_close_match_is_an_error(state):
    """Replaces the old combined test whose oracle was only `"error" in ...`."""
    result = update_availability(state, "ברצלונה", "2027-01-05", False)
    assert result["error"] == "no employee matches 'ברצלונה'"
    assert state.overrides == {}


# Until 8fa9db0 a write also accepted any clearly closest name (0.8 on difflib). That applied
# "דני כהן" and "דינה כהן", whom nobody knows, to דנה כהן. Now a write corrects only another
# spelling of the same name; "איתי דאהן" and "נעה" moved from "resolved" to "asks".
@pytest.mark.parametrize("typo, eid", [
    ("דנה כהנ", "E01"), ("נטע קלין", "E19"), ("יוסי לווי", "E03"), ("דנה  כהן", "E01"),
    ("אלונ רוזנ", "E12"), ("רועי בנ דוד", "E16"), ("איתיי", "E10")])
def test_a_spelling_variant_is_resolved_and_flagged(state, typo, eid):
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


@pytest.mark.parametrize("name, meant", [
    ("דני כהן", "E01"), ("דינה כהן", "E01"), ("הילה וקנן", "E17"), ("איתי דאהן", "E10"),
    ("נעה", "E05"), ("רונית אזולי", "E07")])
def test_a_similar_name_asks_and_writes_nothing_until_confirmed(state, name, meant):
    before = copy.deepcopy((state.current, state.pins))
    result = update_availability(state, name, "2027-01-05", False)
    assert result["error"] == "unknown_name"
    assert meant in {c["employee_id"] for c in result["did_you_mean"]}
    pins = [{"employee_id": "E17", "date": "2027-01-07", "shift": "evening"},  # a good one first
            {"employee_id": name, "date": "2027-01-06", "shift": "morning"}]
    assert solve_schedule(state, WEEK, pins=pins)["error"] == "unknown_name"
    assert state.overrides == {} and (state.current, state.pins) == before
    # The user confirms: the full name works.
    full = state.employee(meant)["name"]
    assert update_availability(state, full, "2027-01-05", False)["employee_id"] == meant
    assert solve_schedule(state, WEEK)["status"] == "ok"


def test_a_bad_pin_keeps_earlier_pins_and_changes(state):
    good = {"employee_id": "הילה וקנין", "date": "2027-01-07", "shift": "evening"}
    update_availability(state, "E19", "2027-01-06", False)
    assert solve_schedule(state, WEEK, pins=[good])["status"] == "ok"
    before = copy.deepcopy((state.current, state.pins, state.overrides, state.previous))
    for bad in ("דני כהן", "יוסי", "", None, "E99", "ברצלונה"):
        pins = [{**good, "date": "2027-01-05"}, {**good, "employee_id": bad}]
        assert "error" in solve_schedule(state, WEEK, pins=pins)
        assert (state.current, state.pins, state.overrides, state.previous) == before


@pytest.mark.parametrize("who", ["", "  ", None, "E99", "ברצלונה"])
def test_a_missing_or_unknown_name_writes_nothing(state, who):
    result = update_availability(state, who, "2027-01-05", False)
    assert "error" in result and "did_you_mean" not in result and state.overrides == {}


def test_a_spelling_that_fits_two_people_is_ambiguous(state):
    result = update_availability(state, "יוסיי", "2027-01-06", False)
    assert result["error"] == "ambiguous_name" and state.overrides == {}
    assert {c["employee_id"] for c in result["candidates"]} == {"E02", "E03"}


def test_reading_may_guess_the_closest_name_and_says_so(state):
    week = get_week(state, WEEK, employee="איתי דאהן")
    assert week["employee"]["employee_id"] == "E10" and "ask the user" in week["name_note"]
    assert "ask the user" not in get_week(state, WEEK, employee="דנה כהנ")["name_note"]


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
