"""Opening a week outside the shipped data: synthetic rows, in memory only."""

from pathlib import Path

from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.synth import with_week
from tools.validate import validate_schedule

DATA = Path(__file__).resolve().parent.parent / "data"


def test_open_week_adds_rows_and_is_solvable():
    state = SchedulingState.fresh()
    before = {p: p.read_bytes() for p in DATA.glob("*.csv")}
    assert state.open_week("2027-02-07") == {"week_start": "2027-02-07", "added": True}
    assert "2027-02-07" in state.dataset.weeks
    assert len(state.dataset.requirements) == 126 + 63
    assert len(state.dataset.availability) == 924 + 22 * 21
    assert solve_schedule(state, "2027-02-07")["status"] == "ok"
    check = validate_schedule(state, "2027-02-07")
    assert check["valid"] and check["violation_count"] == 0
    assert {p: p.read_bytes() for p in DATA.glob("*.csv")} == before  # files untouched


def test_same_week_same_data_and_old_weeks_unchanged():
    a, b = SchedulingState.fresh(), SchedulingState.fresh()
    a.open_week("2027-03-07")
    b.open_week("2027-03-07")
    assert a.dataset.availability.equals(b.dataset.availability)
    assert a.dataset.availability.iloc[:924].equals(SchedulingState.fresh().dataset.availability)


def test_open_week_is_idempotent_and_refreshes_availability_cache():
    state = SchedulingState.fresh()
    assert state.is_available("E01", "2027-01-17", "morning") is False  # no data: not available
    state.open_week("2027-01-17")
    assert state.open_week("2027-01-17") == {"week_start": "2027-01-17", "added": False}
    assert len(state.dataset.requirements) == 126 + 63
    # Friday forklift drivers are always available, as in the shipped weeks
    assert state.is_available("E01", "2027-01-22", "morning") is True


def test_bad_weeks_return_errors():
    state = SchedulingState.fresh()
    assert "error" in state.open_week("2027-02-08")  # a Monday
    assert "error" in state.open_week("next week")
    assert "error" in with_week(state.dataset, "")
    assert state.dataset.weeks == ["2027-01-03", "2027-01-10"]


def test_several_new_weeks_are_feasible():
    state = SchedulingState.fresh()
    for week in ["2027-01-17", "2027-01-24", "2027-01-31", "2027-04-04", "2027-06-27"]:
        state.open_week(week)
        assert solve_schedule(state, week)["status"] == "ok", week
