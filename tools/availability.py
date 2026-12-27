"""Tools: get_week (read) and update_availability (write to the session state)."""

from __future__ import annotations

from datetime import date as date_type

from tools.data import SHIFTS, day_name, week_dates, week_start_of
from tools.state import AUTO_MATCH_MARGIN, AUTO_MATCH_MIN, SchedulingState
from tools.validate import before_cut, validate_schedule


def resolve_employee(state: SchedulingState, employee: str, read_only: bool = False) -> dict:
    """One employee, or {"error": ...}.

    A spelling variant of one employee's name (state.spelling_variants) is resolved and flagged
    with `resolved_from`. Any other similar name may be another person ("דני כהן" is not
    דנה כהן), so it returns `did_you_mean` and the agent asks the user. Only with `read_only`,
    where a wrong guess changes nothing, is the clearly closest name used; it is also flagged
    with `guessed`."""
    found = state.find_employees(employee)
    if not found:
        variants = state.spelling_variants(employee)
        if len(variants) == 1:
            return {**variants[0], "resolved_from": employee}
        found = variants
    if not found:
        close = state.close_matches(employee)
        if close:
            best, runner_up = close[0][0], close[1][0] if len(close) > 1 else 0.0
            if read_only and best >= AUTO_MATCH_MIN and best - runner_up >= AUTO_MATCH_MARGIN:
                return {**close[0][1], "resolved_from": employee, "guessed": True}
            return {"error": "unknown_name", "message": f"no employee is called '{employee}'",
                    "did_you_mean": [{"employee_id": e["employee_id"], "name": e["name"]}
                                     for _, e in close[:3]]}
        return {"error": f"no employee matches '{employee}'"}
    if len(found) > 1:
        return {"error": "ambiguous_name", "message": f"'{employee}' matches several employees",
                "candidates": [{"employee_id": e["employee_id"], "name": e["name"],
                                "skills": e["skills"]} for e in found]}
    return found[0]


def get_week(state: SchedulingState, week_start: str, employee: str | None = None,
             date: str | None = None, shift: str | None = None) -> dict:
    """Current schedule and availability for a week, optionally filtered.

    A stored schedule that breaks a rule from now on (e.g. an absence was recorded and no legal
    schedule exists) is not returned: availability only, and `no_legal_schedule` says why. The
    state keeps it for undo. The app's board hides it by the same validation."""
    if week_start not in state.dataset.weeks:
        return {"error": f"no data for week {week_start}. Known weeks: {state.dataset.weeks}"}
    days = week_dates(week_start)
    if date and date not in days:
        return {"error": f"{date} is not in the week starting {week_start}"}
    if shift and shift not in SHIFTS:
        return {"error": f"unknown shift '{shift}'. Use one of {SHIFTS}"}
    emp_ids = list(state.dataset.employees.employee_id)
    if employee:
        e = resolve_employee(state, employee, read_only=True)
        if "error" in e:
            return e
        emp_ids = [e["employee_id"]]

    names = dict(zip(state.dataset.employees.employee_id, state.dataset.employees["name"],
                     strict=True))
    stored = state.current.get(week_start, [])
    legal = bool(stored) and validate_schedule(state, week_start).get("valid") is True
    rows = stored if legal else []
    slots = []
    for d in [date] if date else days:
        for s in [shift] if shift else SHIFTS:
            assigned = [
                {"employee_id": a["employee_id"], "name": names[a["employee_id"]],
                 "skill": a["skill"]}
                for a in rows
                if a["date"] == d and a["shift"] == s and a["employee_id"] in emp_ids
            ]
            unavailable = [{"employee_id": eid, "name": names[eid]} for eid in emp_ids
                           if not state.is_available(eid, d, s)]
            slots.append({"date": d, "day": day_name(d), "shift": s, "assigned": assigned,
                          "unavailable": unavailable})
    out = {"week_start": week_start, "has_schedule": legal}
    if stored and not legal:
        out["no_legal_schedule"] = (
            "The last schedule of this week now breaks a rule, so it is not in force and is not "
            "shown: an empty 'assigned' does not mean that nobody is needed. Availability is up "
            "to date. Say that there is no legal schedule now; solve_schedule tells whether one "
            "can be built.")
    out["slots"] = slots
    if not date and out["has_schedule"]:  # counts, so the model does not count (zeros included)
        out["week_totals"] = [
            {"employee_id": e, "name": names[e],
             "shifts": sum(a["employee_id"] == e for a in rows),
             "nights": sum(a["employee_id"] == e and a["shift"] == "night" for a in rows)}
            for e in emp_ids]
    if employee:
        out["employee"] = state.employee(emp_ids[0])
        if "resolved_from" in e:
            out["name_note"] = typo_note(e["resolved_from"], e["name"]) + (
                " Before changing anything for this person, ask the user if this is who they meant."
                if e.get("guessed") else "")
    return out


def update_availability(state: SchedulingState, employee: str, date: str, available: bool,
                        shift: str = "all") -> dict:
    """Mark an employee (un)available for one shift or a whole day. Session-only until confirmed."""
    if not isinstance(employee, str) or not employee.strip():
        return {"error": "employee is missing: give an employee id (E01) or a name"}
    if not isinstance(date, str):
        return {"error": "date is missing: give an ISO date, e.g. 2027-01-05"}
    if not isinstance(available, bool):
        return {"error": "available must be true or false"}
    try:  # fromisoformat also accepts 20270105, which would match no day of the data
        week_start_of(date)
        iso = date == date_type.fromisoformat(date).isoformat()
    except ValueError:
        iso = False
    if not iso:
        return {"error": f"date '{date}' is not an ISO date, e.g. 2027-01-05"}
    e = resolve_employee(state, employee)
    if "error" in e:
        return e
    if week_start_of(date) not in state.dataset.weeks:
        return {"error": f"{date} is outside the planning horizon {state.dataset.weeks}"}
    if shift != "all" and shift not in SHIFTS:
        return {"error": f"unknown shift '{shift}'. Use one of {SHIFTS} or 'all'"}
    shifts = SHIFTS if shift == "all" else [shift]
    week = week_start_of(date)
    # Cancelling an absence gives back the original availability. Writing True for all three
    # shifts would also open shifts that were closed before the absence was reported.
    cancelled = [s for s in shifts if available
                 and state.overrides.get((e["employee_id"], date, s)) is False]
    for s in shifts:
        if cancelled:
            state.overrides.pop((e["employee_id"], date, s), None)
        else:
            state.overrides[(e["employee_id"], date, s)] = bool(available)
    if cancelled:
        state.undo_weeks.add(week)
    still_closed = [s for s in shifts if available
                    and not state.is_available(e["employee_id"], date, s)]
    past = [s for s in shifts if before_cut(date, s, state.today, state.now_shift)]
    affected = [a for a in state.current.get(week, [])
                if a["employee_id"] == e["employee_id"] and a["date"] == date
                and a["shift"] in shifts and not available]
    return {"updated": True, "employee_id": e["employee_id"], "name": e["name"], "date": date,
            "day": day_name(date), "shifts": shifts, "available": bool(available),
            "currently_scheduled_in_these_slots": affected,
            "next_step": ("run solve_schedule to rebuild the week"
                          if (affected and len(past) < len(shifts)) or cancelled else None),
            **({"note": "was not scheduled in these shifts, so nobody has to be replaced"}
               if not available and not affected else {}),
            **({"cancelled_absence": cancelled} if cancelled else {}),
            **({"still_unavailable": still_closed,
                "still_unavailable_note": "closed in the original data too. Only if the user says "
                                          "the employee can work them, call again for that shift"}
               if still_closed else {}),
            **({"already_happened": past, "already_happened_note":
                "these shifts are history: the absence is recorded, the schedule of them stays"}
               if past else {}),
            **({"name_note": typo_note(e["resolved_from"], e["name"])}
               if "resolved_from" in e else {})}


def typo_note(query: str, name: str) -> str:
    return f"'{query}' was read as '{name}' (closest name). Tell the user which name you used."
