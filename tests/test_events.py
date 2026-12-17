"""Stochastic mid-week events (tests/CASES.md E1-E12).

Red stage: the functions in sim/events.py start as `raise NotImplementedError`.
"""

import random

import pytest

from sim.events import DEFAULT_RATES, apply_event, generate_week_events, sample_day_events
from tools.data import week_dates
from tools.state import SchedulingState

WEEK = "2027-01-03"
DAYS = week_dates(WEEK)
SEEDS = range(200)


@pytest.fixture
def state():
    return SchedulingState.fresh()


def scheduled(state, eid, day, shift):
    return any(a["employee_id"] == eid and a["date"] == day and a["shift"] == shift
               for a in state.current[WEEK])


def test_e1_same_seed_same_events():
    a = generate_week_events(SchedulingState.fresh(), WEEK, seed=7)
    b = generate_week_events(SchedulingState.fresh(), WEEK, seed=7)
    assert a == b and a  # seed 7 is not an empty week


def test_e2_different_seeds_give_different_weeks(state):
    weeks = {repr(generate_week_events(state, WEEK, seed=s)) for s in range(20)}
    assert len(weeks) > 10


def test_e3_absence_hits_a_worker_who_is_scheduled_then(state):
    absences = [e for s in SEEDS for e in generate_week_events(state, WEEK, seed=s)
                if e["type"] == "absence"]
    assert absences
    assert all(scheduled(state, e["employee_id"], e["date"], e["shift"]) for e in absences)


def test_e4_forklift_operators_are_hit_more_often(state):
    """Spec: half of the absences target a scheduled forklift operator on purpose (the case the
    lecturer named). Forklift positions are 3 of 14 a day, so without the bias the share
    would be about 0.21; with it, about 0.5 + 0.5 * 0.21 = 0.61."""
    absences = [e for s in SEEDS for e in generate_week_events(state, WEEK, seed=s)
                if e["type"] == "absence"]
    share = sum(e["skill"] == "forklift" for e in absences) / len(absences)
    assert 0.5 < share < 0.72


def test_e5_zero_rates_no_events(state):
    zero = {k: 0.0 for k in DEFAULT_RATES}
    assert all(generate_week_events(state, WEEK, seed=s, rates=zero) == [] for s in range(30))


def test_e6_rate_one_means_one_absence_every_day(state):
    only_absence = {"absence": 1.0, "sick": 0.0, "return": 0.0}
    events = generate_week_events(state, WEEK, seed=1, rates=only_absence)
    assert [e["date"] for e in events] == DAYS


def test_e7_apply_absence_changes_only_that_slot(state):
    event = {"type": "absence", "employee_id": "E01", "date": DAYS[3], "shift": "morning"}
    state.overrides[("E01", DAYS[3], "evening")] = True
    result = apply_event(state, event)
    assert result["updated"] is True
    assert state.is_available("E01", DAYS[3], "morning") is False
    assert state.is_available("E01", DAYS[3], "evening") is True


def test_e8_apply_sick_blocks_the_rest_of_the_week(state):
    apply_event(state, {"type": "sick", "employee_id": "E03", "date": DAYS[4]})
    for day in DAYS[4:]:
        assert not any(state.is_available("E03", day, s) for s in ("morning", "evening", "night"))
    state.overrides.clear()
    assert state.is_available("E03", DAYS[3], "night") == SchedulingState.fresh().is_available(
        "E03", DAYS[3], "night")


def test_e9_apply_return_makes_available(state):
    state.overrides[("E12", DAYS[5], "morning")] = False
    apply_event(state, {"type": "return", "employee_id": "E12", "date": DAYS[5],
                        "shift": "morning"})
    assert state.is_available("E12", DAYS[5], "morning") is True


def test_e10_every_event_has_a_hebrew_message_with_name_and_date(state):
    names = dict(zip(state.dataset.employees.employee_id, state.dataset.employees["name"],
                     strict=True))
    events = [e for s in range(30) for e in generate_week_events(state, WEEK, seed=s)]
    assert {e["type"] for e in events} == {"absence", "sick", "return"}
    for e in events:
        assert names[e["employee_id"]] in e["message_he"] and e["date"] in e["message_he"]


def test_e11_events_are_inside_the_week_and_in_order(state):
    for s in range(30):
        events = generate_week_events(state, WEEK, seed=s)
        dates = [e["date"] for e in events]
        assert dates == sorted(dates) and set(dates) <= set(DAYS)


def test_e12_invalid_input(state):
    with pytest.raises(ValueError, match="rate"):
        generate_week_events(state, WEEK, seed=1, rates={"absence": 1.5})
    with pytest.raises(ValueError, match="not in the week"):
        sample_day_events(state, WEEK, "2027-01-10", random.Random(1))
    with pytest.raises(ValueError, match="event type"):
        apply_event(state, {"type": "flood", "employee_id": "E01", "date": DAYS[0]})
