"""Tool: validate_schedule. The single source of truth for "is this schedule valid"."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

from tools.data import SHIFTS, week_dates
from tools.state import SchedulingState


def _shift_day(day: str, delta: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=delta)).isoformat()


def neighbour_rest_blocks(state: SchedulingState, week_start: str) -> tuple[set[str], set[str]]:
    """Rule 3 across the week boundary, from the published schedules of the neighbouring weeks.

    Returns (worked the night before this week starts, works the morning after this week ends).
    The first group may not work this week's first morning; the second may not work its last night.
    """
    days = week_dates(week_start)
    before, after = _shift_day(days[0], -1), _shift_day(days[-1], 1)
    prev_week, next_week = _shift_day(week_start, -7), _shift_day(week_start, 7)
    night_before = {a["employee_id"] for a in state.current.get(prev_week, [])
                    if a["date"] == before and a["shift"] == "night"}
    morning_after = {a["employee_id"] for a in state.current.get(next_week, [])
                     if a["date"] == after and a["shift"] == "morning"}
    return night_before, morning_after


def check_schedule(state: SchedulingState, week_start: str, assignments: list[dict]) -> list[dict]:
    """Return every rule violation in `assignments` for the given week (empty list = valid)."""
    violations: list[dict] = []
    days = week_dates(week_start)
    day_index = {d: i for i, d in enumerate(days)}

    # Rule 1: coverage, with the right skill.
    have = Counter((a["date"], a["shift"], a["skill"]) for a in assignments)
    req = state.dataset.requirements
    for r in req[req["date"].isin(days)].itertuples():
        got = have.get((r.date, r.shift, r.skill), 0)
        if got < r.count:
            violations.append({
                "rule": "coverage", "date": r.date, "shift": r.shift, "skill": r.skill,
                "detail": f"needs {r.count}, has {got}",
            })

    per_emp_day: dict[tuple[str, str], list[str]] = defaultdict(list)
    per_emp_week: Counter = Counter()
    for a in assignments:
        emp = state.employee(a["employee_id"])
        if emp is None:
            violations.append({"rule": "unknown_employee", "employee_id": a["employee_id"]})
            continue
        if a["date"] not in day_index or a["shift"] not in SHIFTS:
            violations.append({"rule": "bad_slot", "employee_id": a["employee_id"],
                               "date": a["date"], "shift": a["shift"]})
            continue
        if a["skill"] not in emp["skills"]:
            violations.append({"rule": "skill", "employee_id": a["employee_id"], "date": a["date"],
                               "shift": a["shift"], "detail": f"does not have skill {a['skill']}"})
        # Rule 4: availability.
        if not state.is_available(a["employee_id"], a["date"], a["shift"]):
            violations.append({"rule": "availability", "employee_id": a["employee_id"],
                               "date": a["date"], "shift": a["shift"]})
        per_emp_day[(a["employee_id"], a["date"])].append(a["shift"])
        per_emp_week[a["employee_id"]] += 1

    # Rule 2: one shift per day, weekly maximum.
    for (eid, day), shifts in per_emp_day.items():
        if len(shifts) > 1:
            violations.append({"rule": "one_shift_per_day", "employee_id": eid, "date": day,
                               "detail": f"{len(shifts)} shifts: {', '.join(sorted(shifts))}"})
    for eid, n in per_emp_week.items():
        emp = state.employee(eid)
        if emp and n > emp["max_shifts_per_week"]:
            violations.append({"rule": "max_shifts_per_week", "employee_id": eid,
                               "detail": f"{n} shifts, max {emp['max_shifts_per_week']}"})

    # Rule 3: no morning right after a night.
    for (eid, day), shifts in per_emp_day.items():
        i = day_index[day]
        if "night" in shifts and i + 1 < len(days) and "morning" in per_emp_day.get(
            (eid, days[i + 1]), []
        ):
            violations.append({"rule": "rest_after_night", "employee_id": eid,
                               "date": days[i + 1], "detail": f"night on {day}, then morning"})
    night_before, morning_after = neighbour_rest_blocks(state, week_start)
    for (eid, day), shifts in per_emp_day.items():
        if day == days[0] and "morning" in shifts and eid in night_before:
            violations.append({"rule": "rest_after_night", "employee_id": eid, "date": day,
                               "detail": f"night on {_shift_day(day, -1)} (previous week), "
                                         "then morning"})
        if day == days[-1] and "night" in shifts and eid in morning_after:
            violations.append({"rule": "rest_after_night", "employee_id": eid,
                               "date": _shift_day(day, 1),
                               "detail": f"night on {day}, then morning (next week)"})
    return violations


def validate_schedule(state: SchedulingState, week_start: str,
                      schedule: list[dict] | None = None) -> dict:
    """Validate `schedule`, or the current schedule of the week when none is given."""
    if week_start not in state.dataset.weeks:
        return {"error": f"no data for week {week_start}. Known weeks: {state.dataset.weeks}"}
    assignments = schedule if schedule is not None else state.current.get(week_start)
    if not assignments:
        return {"error": f"there is no schedule for week {week_start} yet; run solve_schedule"}
    try:
        violations = check_schedule(state, week_start, assignments)
    except (KeyError, TypeError) as exc:
        return {"error": f"schedule has a malformed assignment: {exc}"}
    return {"week_start": week_start, "valid": not violations,
            "violation_count": len(violations), "violations": violations}
