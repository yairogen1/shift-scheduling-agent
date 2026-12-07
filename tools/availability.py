"""Tools: get_week (read) and update_availability (write to the session state)."""

from __future__ import annotations

from tools.data import SHIFTS, week_dates, week_start_of
from tools.state import SchedulingState


def _resolve(state: SchedulingState, employee: str) -> dict:
    found = state.find_employees(employee)
    if not found:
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
    return out


def update_availability(state: SchedulingState, employee: str, date: str, available: bool,
                        shift: str = "all") -> dict:
    """Mark an employee (un)available for one shift or a whole day. Session-only until confirmed."""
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
            "next_step": "run solve_schedule to rebuild the week" if affected else None}
