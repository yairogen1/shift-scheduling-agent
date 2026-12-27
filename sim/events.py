"""Random mid-week events for the stochastic edge cases the lecturer asked for (requirement 2).

Each day of the week, independently:
- absence (rate 0.20): a worker scheduled that day cannot come to their shift. Half of the
  time the absent worker is a scheduled forklift operator on purpose ("a forklift operator
  is suddenly absent" is the lecturer's example), otherwise any scheduled worker.
- sick (rate 0.05): a worker scheduled that day is sick from that day to the end of the week.
- return (rate 0.05): someone who was not available for a shift that day becomes available.

Events only touch availability, so the agent can handle each one with its existing tools
(update_availability, then solve_schedule). Each event carries a Hebrew message, as a manager
would type it. The same seed always gives the same events.
"""

from __future__ import annotations

import random

from tools.availability import update_availability
from tools.data import (
    DAY_NAMES_HE,
    SHIFT_NAMES_HE,
    SHIFTS,
    SKILL_NAMES_HE,
    week_dates,
    week_start_of,
)
from tools.state import SchedulingState

DEFAULT_RATES = {"absence": 0.2, "sick": 0.05, "return": 0.05}
FORKLIFT_BIAS = 0.5
EVENT_TYPES = ("absence", "sick", "return")


def _check_rates(rates: dict | None) -> dict:
    merged = {**DEFAULT_RATES, **(rates or {})}
    for kind, p in merged.items():
        if kind not in EVENT_TYPES:
            raise ValueError(f"unknown event type in rates: {kind}")
        if not 0.0 <= p <= 1.0:
            raise ValueError(f"rate for {kind} must be between 0 and 1, got {p}")
    return merged


def _message(state: SchedulingState, event: dict) -> str:
    emp = state.employee(event["employee_id"])
    day = event["date"]
    day_he = DAY_NAMES_HE[week_dates(week_start_of(day)).index(day)]
    if event["type"] == "absence":
        return (f"{emp['name']} ({SKILL_NAMES_HE[event['skill']]}) לא יכול/ה להגיע למשמרת "
                f"ה{SHIFT_NAMES_HE[event['shift']]} ביום {day_he}, {day}.")
    if event["type"] == "sick":
        return f"{emp['name']} חולה מיום {day_he}, {day}, ועד סוף השבוע."
    return (f"{emp['name']} יכול/ה לעבוד בכל זאת במשמרת ה{SHIFT_NAMES_HE[event['shift']]} "
            f"ביום {day_he}, {day}.")


def sample_day_events(state: SchedulingState, week_start: str, day: str, rng: random.Random,
                      rates: dict | None = None) -> list[dict]:
    """The events of one day, drawn against the schedule and availability as they are now.
    Does not change `state`. Always draws the same number of random numbers, so a seed gives
    the same sequence whatever happened on earlier days."""
    r = _check_rates(rates)
    if day not in week_dates(week_start):
        raise ValueError(f"{day} is not in the week starting {week_start}")
    on_day = sorted((a for a in state.current.get(week_start, []) if a["date"] == day),
                    key=lambda a: (SHIFTS.index(a["shift"]), a["skill"], a["employee_id"]))
    events = []

    hit, biased, pick = rng.random(), rng.random(), rng.random()
    if hit < r["absence"] and on_day:
        forklift = [a for a in on_day if a["skill"] == "forklift"]
        pool = forklift if biased < FORKLIFT_BIAS and forklift else on_day
        a = pool[int(pick * len(pool))]
        events.append({"type": "absence", "employee_id": a["employee_id"], "date": day,
                       "shift": a["shift"], "skill": a["skill"]})

    hit, pick = rng.random(), rng.random()
    if hit < r["sick"] and on_day:
        a = on_day[int(pick * len(on_day))]
        events.append({"type": "sick", "employee_id": a["employee_id"], "date": day})

    hit, pick = rng.random(), rng.random()
    unavailable = [(eid, sh) for eid in state.dataset.employees.employee_id for sh in SHIFTS
                   if not state.is_available(eid, day, sh)]
    if hit < r["return"] and unavailable:
        eid, sh = unavailable[int(pick * len(unavailable))]
        events.append({"type": "return", "employee_id": eid, "date": day, "shift": sh})

    for e in events:
        e["message_he"] = _message(state, e)
    return events


def generate_week_events(state: SchedulingState, week_start: str, seed: int,
                         rates: dict | None = None) -> list[dict]:
    """All events of a week, drawn against the current schedule (without applying them)."""
    _check_rates(rates)
    rng = random.Random(seed)
    return [e for day in week_dates(week_start)
            for e in sample_day_events(state, week_start, day, rng, rates)]


def apply_event(state: SchedulingState, event: dict) -> dict:
    """Apply an event to the session's availability through the agent's own tool."""
    kind, eid, day = event.get("type"), event.get("employee_id"), event.get("date")
    if kind not in EVENT_TYPES:
        raise ValueError(f"unknown event type: {kind!r}")
    if kind == "absence":
        return update_availability(state, eid, day, False, event["shift"])
    if kind == "return":
        result = update_availability(state, eid, day, True, event["shift"])
        if result.get("still_unavailable"):  # the event says the employee CAN work this shift
            result = update_availability(state, eid, day, True, event["shift"])
        return result
    days = [d for d in week_dates(week_start_of(day)) if d >= day]
    results = [update_availability(state, eid, d, False) for d in days]
    return {"updated": all(r.get("updated") for r in results), "employee_id": eid,
            "days": days}
