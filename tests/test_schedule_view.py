"""UI table helpers: grid shape, change highlighting, CSV export, violation text."""

import io

import pandas as pd

from tools.availability import update_availability
from tools.solver import solve_schedule
from tools.state import SchedulingState
from ui.schedule_view import CHANGED_STYLE, grid_styles, schedule_csv, schedule_grid, violation_text

WEEK = "2027-01-03"


def test_grid_shape_and_no_changes_before_solve():
    state = SchedulingState.fresh()
    names, changed = schedule_grid(state, WEEK)
    assert names.shape == (9, 7)  # 3 shifts x 3 skills, 7 days
    assert not changed.to_numpy().any()
    assert grid_styles(changed).shape == (9, 7)


def test_changes_are_marked_after_solve():
    state = SchedulingState.fresh()
    worked = state.current[WEEK][0]
    update_availability(state, worked["employee_id"], worked["date"], False, worked["shift"])
    assert solve_schedule(state, WEEK)["status"] == "ok"
    _, changed = schedule_grid(state, WEEK)
    assert changed.to_numpy().any()
    styles = grid_styles(changed)
    assert (styles == CHANGED_STYLE).to_numpy().sum() == changed.to_numpy().sum()


def test_csv_has_every_assignment_and_hebrew():
    state = SchedulingState.fresh()
    raw = schedule_csv(state, WEEK)
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM for Excel
    df = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
    assert len(df) == len(state.current[WEEK])
    assert {"date", "shift_he", "skill_he", "employee_id", "name"} <= set(df.columns)


def test_violation_text_is_hebrew():
    state = SchedulingState.fresh()
    line = violation_text(state, {"rule": "rest_after_night", "employee_id": "E01",
                                  "date": "2027-01-05", "detail": "x"})
    assert "בוקר מיד אחרי לילה" in line and "דנה כהן" in line


def test_first_build_of_a_week_marks_nothing():
    state = SchedulingState.fresh()
    week2 = state.dataset.weeks[1]
    assert not state.current.get(week2)  # no published baseline for week 2
    assert solve_schedule(state, week2)["status"] == "ok"
    _, changed = schedule_grid(state, week2)
    assert not changed.to_numpy().any()
