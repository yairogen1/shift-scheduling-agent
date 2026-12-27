"""Features built on separate branches that meet here: approved schedules + any week, and the
shift cut + the day-level shortage count."""

from tools.solver import solve_schedule
from tools.state import SchedulingState

NEW_WEEK = "2027-01-24"  # not in data/*.csv
FRIDAY = "2027-01-08"


def test_an_approved_schedule_of_a_new_week_is_loaded_again(tmp_path):
    state = SchedulingState.fresh()
    state.open_week(NEW_WEEK)
    assert solve_schedule(state, NEW_WEEK)["status"] == "ok"
    path = state.save_confirmed(NEW_WEEK, tmp_path)

    again = SchedulingState.resume(runtime_dir=tmp_path)
    assert again.skipped == [] and again.loaded == {NEW_WEEK: path}
    assert again.current[NEW_WEEK] == state.current[NEW_WEEK]
    assert NEW_WEEK in again.dataset.weeks
    assert NEW_WEEK not in SchedulingState.fresh().dataset.weeks  # the shipped data is untouched


def _friday_evening(sick):
    state = SchedulingState.fresh()
    state.today, state.now_shift = FRIDAY, "evening"
    for eid in sick:
        for shift in ("morning", "evening", "night"):
            state.overrides[eid, FRIDAY, shift] = False
    return solve_schedule(state, "2027-01-03")


def test_day_shortage_counts_only_what_can_still_change():
    # Morning: E01 and E08 already worked. Evening and night are open; E03 (evening) is sick.
    result = _friday_evening(["E03"])
    assert result["status"] == "infeasible"
    assert sum(u["missing"] for u in result["uncovered"]) == 1
    assert result["day_shortages"] == [{
        "date": FRIDAY, "day": "שישי", "skill": "forklift", "slots": 2, "people_available": 1,
        "short_by": 1, "available": [{"employee_id": "E16", "name": "רועי בן דוד"}]}]


def test_someone_who_worked_the_morning_and_went_home_sick_does_not_change_the_count():
    both, one = _friday_evening(["E01", "E03"]), _friday_evening(["E03"])
    assert both["day_shortages"] == one["day_shortages"]
