"""Tools: get_week (read) and update_availability (write to the session state)."""

from __future__ import annotations

from tools.data import SHIFTS, week_dates, week_start_of
from tools.state import AUTO_MATCH_MARGIN, AUTO_MATCH_MIN, SchedulingState


def _resolve(state: SchedulingState, employee: str) -> dict:
    """One employee, or {"error": ...}. A clear typo is resolved and flagged with
    `resolved_from`; an unclear one returns `did_you_mean` so the agent asks the user."""
    found = state.find_employees(employee)
    if not found:
        close = state.close_matches(employee)
        if close:
            best, runner_up = close[0][0], close[1][0] if len(close) > 1 else 0.0
            if best >= AUTO_MATCH_MIN and best - runner_up >= AUTO_MATCH_MARGIN:
                return {**close[0][1], "resolved_from": employee}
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
    """Current schedule and availability for a week, optionally filtered."""
    if week_start not in state.dataset.weeks:
        return {"error": f"no data for week {week_start}. Known weeks: {state.dataset.weeks}"}
    days = week_dates(week_start)
    if date and date not in days:
        return {"error": f"{date} is not in the week starting {week_start}"}
    if shift and shift not in SHIFTS:
        return {"error": f"unknown shift '{shift}'. Use one of {SHIFTS}"}
    emp_ids = list(state.dataset.employees.employee_id)
    if employee:
        e = _resolve(state, employee)
        if "error" in e:
            return e
        emp_ids = [e["employee_id"]]
        resolved_from = e.get("resolved_from")

    names = dict(zip(state.dataset.employees.employee_id, state.dataset.employees["name"],
                     strict=True))
    slots = []
    for d in [date] if date else days:
        for s in [shift] if shift else SHIFTS:
            assigned = [
                {"employee_id": a["employee_id"], "name": names[a["employee_id"]],
                 "skill": a["skill"]}
                for a in state.current.get(week_start, [])
                if a["date"] == d and a["shift"] == s and a["employee_id"] in emp_ids
            ]
            unavailable = [{"employee_id": eid, "name": names[eid]} for eid in emp_ids
                           if not state.is_available(eid, d, s)]
            slots.append({"date": d, "shift": s, "assigned": assigned, "unavailable": unavailable})
    out = {"week_start": week_start, "has_schedule": bool(state.current.get(week_start)),
           "slots": slots}
    if employee:
        out["employee"] = state.employee(emp_ids[0])
        if resolved_from:
            out["name_note"] = _typo_note(resolved_from, out["employee"]["name"])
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
    try:
        week_start_of(date)
    except ValueError:
        return {"error": f"date '{date}' is not an ISO date, e.g. 2027-01-05"}
    e = _resolve(state, employee)
    if "error" in e:
        return e
    if week_start_of(date) not in state.dataset.weeks:
        return {"error": f"{date} is outside the planning horizon {state.dataset.weeks}"}
    if shift != "all" and shift not in SHIFTS:
        return {"error": f"unknown shift '{shift}'. Use one of {SHIFTS} or 'all'"}
    shifts = SHIFTS if shift == "all" else [shift]
    for s in shifts:
        state.overrides[(e["employee_id"], date, s)] = bool(available)
    week = week_start_of(date)
    affected = [a for a in state.current.get(week, [])
                if a["employee_id"] == e["employee_id"] and a["date"] == date
                and a["shift"] in shifts and not available]
    return {"updated": True, "employee_id": e["employee_id"], "name": e["name"], "date": date,
            "shifts": shifts, "available": bool(available),
            "currently_scheduled_in_these_slots": affected,
            "next_step": "run solve_schedule to rebuild the week" if affected else None,
            **({"name_note": _typo_note(e["resolved_from"], e["name"])}
               if "resolved_from" in e else {})}


def _typo_note(query: str, name: str) -> str:
    return f"'{query}' was read as '{name}' (closest name). Tell the user which name you used."
