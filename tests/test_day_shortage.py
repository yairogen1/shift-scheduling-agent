"""Infeasible weeks explain the day-level count, not only per-person reasons.

Case from a real app conversation (2026-12-18): week 2027-01-17, Sunday. Alon (E12) and Neta
(E19) call off, then Yossi Levi (E03) and Omer (E08) refuse to step in. Sunday needs three
forklift slots (morning, evening, night) and only Dana (E01) and Roi (E16) can drive. With one
shift per day, no reshuffle can fix it; the agent must say so and not suggest moving Dana.
"""

from tools.availability import update_availability
from tools.solver import solve_schedule
from tools.state import SchedulingState

WEEK = SUNDAY = "2027-01-17"


def _sunday_without(*eids: str) -> SchedulingState:
    state = SchedulingState.fresh()
    state.open_week(WEEK)
    assert solve_schedule(state, WEEK)["status"] == "ok"
    for eid in eids:
        update_availability(state, eid, SUNDAY, False)
    return state


def test_count_shortage_is_reported_for_the_day_and_skill():
    result = solve_schedule(_sunday_without("E12", "E19", "E03", "E08"), WEEK)
    assert result["status"] == "infeasible"
    assert result["day_shortages"] == [{
        "date": SUNDAY, "day": "ראשון", "skill": "forklift", "slots": 3, "people_available": 2,
        "short_by": 1, "available": [{"employee_id": "E01", "name": "דנה כהן"},
                                        {"employee_id": "E16", "name": "רועי בן דוד"}],
    }]


def test_busy_reason_names_the_other_shift():
    result = solve_schedule(_sunday_without("E12", "E19", "E03", "E08"), WEEK)
    busy = [c for gap in result["uncovered"] for c in gap["candidates_not_used"]
            if c["reason"].startswith("already works")]
    assert {c["employee_id"] for c in busy} == {"E01", "E16"}
    gap_shift = result["uncovered"][0]["shift"]
    for c in busy:
        assert c["works"]["date"] == SUNDAY and c["works"]["shift"] != gap_shift


def test_no_count_shortage_when_people_are_enough():
    # Two call-offs only: Yossi and Omer can still drive, and the week is solvable.
    assert solve_schedule(_sunday_without("E12", "E19"), WEEK)["status"] == "ok"


def test_friday_shortage_still_counts():
    state = SchedulingState.fresh()
    update_availability(state, "E01", "2027-01-08", False)  # planted Friday forklift case
    result = solve_schedule(state, "2027-01-03")
    shortage = result["day_shortages"][0]
    assert shortage["date"] == "2027-01-08" and shortage["skill"] == "forklift"
    assert shortage["slots"] == shortage["people_available"] + shortage["short_by"]


def test_step_label_shows_the_count():
    from ui.schedule_view import step_summary

    result = solve_schedule(_sunday_without("E12", "E19", "E03", "E08"), WEEK)
    label, failed = step_summary("solve_schedule", {"week_start": WEEK}, result)
    assert failed and "ראשון 17/1: 3 משמרות מלגזן, 2 זמינים" in label
