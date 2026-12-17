"""Tool: solve_schedule. CP-SAT model of the weekly shift problem.

Coverage is modelled with slack variables that carry a large penalty. If the best solution
still needs slack, the week is infeasible and the slack tells us exactly which requirements
cannot be covered, so the agent can explain it instead of guessing.
"""

from __future__ import annotations

from datetime import date

from ortools.sat.python import cp_model

from tools.data import SHIFTS, week_dates
from tools.state import SchedulingState
from tools.validate import check_schedule, neighbour_rest_blocks

SLACK_PENALTY = 10_000
CHANGE_PENALTY = 10  # keep the new schedule close to the current one
# Fairness: minimize (max - min) night shifts among employees who can work nights. On a
# re-solve, moving one night costs at least 2 changes (20 > 3), so fairness only breaks ties
# there; it shapes the schedule when building a week from scratch.
FAIRNESS_PENALTY = 3


def _diff(old: list[dict], new: list[dict]) -> dict:
    key = lambda a: (a["date"], a["shift"], a["skill"], a["employee_id"])  # noqa: E731
    o, n = {key(a) for a in old}, {key(a) for a in new}
    as_dicts = lambda s: [dict(zip(("date", "shift", "skill", "employee_id"), k, strict=True))  # noqa: E731
                          for k in sorted(s)]
    return {"added": as_dicts(n - o), "removed": as_dicts(o - n)}


def _explain_gap(state: SchedulingState, day: str, shift: str, skill: str,
                 week_load: dict[str, int], day_busy: set[tuple[str, str]]) -> list[dict]:
    """Who has the skill but could not be used, and why. Feeds the agent's suggestion."""
    out = []
    for e in state.dataset.employees.itertuples():
        if skill not in e.skills.split(";"):
            continue
        if not state.is_available(e.employee_id, day, shift):
            reason = "not available"
        elif (e.employee_id, day) in day_busy:
            reason = "already works another shift that day"
        elif week_load.get(e.employee_id, 0) >= e.max_shifts_per_week:
            reason = f"already at weekly maximum ({e.max_shifts_per_week})"
        else:
            reason = "blocked by the rest rule (night before / morning after)"
        out.append({"employee_id": e.employee_id, "name": e.name, "reason": reason})
    return out


def solve_schedule(state: SchedulingState, week_start: str, pins: list[dict] | None = None,
                   time_limit_s: float = 10.0, fairness_weight: int = FAIRNESS_PENALTY,
                   freeze_before: str | None = None) -> dict:
    """Build a schedule for the week.

    pins: optional list of {"employee_id", "date", "shift"} that must be in the schedule
          (e.g. "put Moshe on Tuesday morning").
    fairness_weight: weight of the night-spread term; 0 turns it off (experiments only, not
          exposed to the agent).
    freeze_before: ISO date; days before it already happened and are kept exactly as they are
          (they still count toward the weekly maximum and the rest rule). Defaults to
          state.today. Not exposed to the agent, so the model cannot rewrite the past.
    """
    if week_start not in state.dataset.weeks:
        return {"error": f"no data for week {week_start}. Known weeks: {state.dataset.weeks}"}
    week_days = week_dates(week_start)
    freeze = freeze_before if freeze_before is not None else state.today
    if freeze is not None:
        try:
            date.fromisoformat(freeze)
        except (TypeError, ValueError):
            return {"error": f"freeze_before must be an ISO date, got {freeze!r}"}
    frozen_days = [d for d in week_days if freeze and d < freeze]
    days = [d for d in week_days if d not in frozen_days]  # the days we may still plan
    if not days:
        return {"error": f"every day of week {week_start} is before {freeze}: nothing left to plan"}
    frozen = [a for a in state.current.get(week_start, []) if a["date"] in frozen_days]
    frozen_load: dict[str, int] = {}
    for a in frozen:
        frozen_load[a["employee_id"]] = frozen_load.get(a["employee_id"], 0) + 1
    emps = state.dataset.employees.to_dict("records")
    req = state.dataset.requirements
    req = req[req["date"].isin(days)]
    pins = pins or []
    for p in pins:
        if state.employee(p.get("employee_id", "")) is None:
            return {"error": f"unknown employee_id in pins: {p.get('employee_id')}"}
        if p.get("date") in frozen_days:
            return {"error": f"pin on {p['date']}, a day that already happened (frozen): {p}"}
        if p.get("date") not in days or p.get("shift") not in SHIFTS:
            return {"error": f"pin outside week {week_start} or bad shift: {p}"}

    m = cp_model.CpModel()
    x = {}  # (eid, day, shift, skill) -> bool
    for e in emps:
        for day in days:
            for sh in SHIFTS:
                if not state.is_available(e["employee_id"], day, sh):
                    continue
                for sk in e["skills"].split(";"):
                    x[e["employee_id"], day, sh, sk] = m.new_bool_var("")

    def works(eid, day, sh):
        return [v for (e, d, s, _), v in x.items() if e == eid and d == day and s == sh]

    slack = {}
    for r in req.itertuples():
        vars_ = [v for (_, d, s, k), v in x.items()
                 if d == r.date and s == r.shift and k == r.skill]
        slack[r.date, r.shift, r.skill] = sv = m.new_int_var(0, r.count, "")
        m.add(sum(vars_) + sv == r.count)  # exact coverage, no idle extras

    nights = {}
    for e in emps:
        eid = e["employee_id"]
        week_vars = [v for (ee, *_), v in x.items() if ee == eid]
        m.add(sum(week_vars) + frozen_load.get(eid, 0) <= e["max_shifts_per_week"])
        for i, day in enumerate(days):
            m.add(sum(v for sh in SHIFTS for v in works(eid, day, sh)) <= 1)
            if i + 1 < len(days):
                m.add(sum(works(eid, day, "night")) + sum(works(eid, days[i + 1], "morning")) <= 1)
        frozen_nights = sum(1 for a in frozen if a["employee_id"] == eid and a["shift"] == "night")
        nights[eid] = frozen_nights + sum(
            v for (ee, d, s, _), v in x.items() if ee == eid and s == "night")

    # Rest rule from the last frozen day into the first day we plan.
    if frozen_days:
        for a in frozen:
            if a["date"] == frozen_days[-1] and a["shift"] == "night":
                m.add(sum(works(a["employee_id"], days[0], "morning")) == 0)

    # Rule 3 across the week boundary, against the neighbouring weeks' published schedules.
    night_before, morning_after = neighbour_rest_blocks(state, week_start)
    for eid in night_before if not frozen_days else ():
        m.add(sum(works(eid, days[0], "morning")) == 0)
    for eid in morning_after:
        m.add(sum(works(eid, days[-1], "night")) == 0)

    infeasible_pins = []
    for p in pins:
        vs = works(p["employee_id"], p["date"], p["shift"])
        if not vs:
            infeasible_pins.append({**p, "reason": "employee is not available in that slot"})
        else:
            m.add(sum(vs) == 1)
    if infeasible_pins:
        return {"week_start": week_start, "status": "infeasible", "pin_conflicts": infeasible_pins}

    current = {(a["employee_id"], a["date"], a["shift"], a["skill"])
               for a in state.current.get(week_start, [])}
    changes = sum((1 - v) if k in current else v for k, v in x.items())
    max_n, min_n = m.new_int_var(0, 7, ""), m.new_int_var(0, 7, "")
    night_workers = [nights[e["employee_id"]] for e in emps
                     if any(k[0] == e["employee_id"] and k[2] == "night" for k in x)]
    if night_workers:  # spread nights among people who can work them
        m.add_max_equality(max_n, night_workers)
        m.add_min_equality(min_n, night_workers)
    else:
        m.add(max_n == 0)
        m.add(min_n == 0)
    m.minimize(SLACK_PENALTY * sum(slack.values()) + CHANGE_PENALTY * changes
               + fairness_weight * (max_n - min_n))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_workers = 8
    solver.parameters.random_seed = 0
    status = solver.solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # Only hard constraints left are pins + rest/one-shift rules.
        return {"week_start": week_start, "status": "infeasible",
                "pin_conflicts": pins, "detail": "pinned shifts break the one-shift or rest rule"}

    assignments = frozen + [{"date": d, "shift": s, "skill": k, "employee_id": e}
                            for (e, d, s, k), v in x.items() if solver.value(v)]
    assignments.sort(
        key=lambda a: (a["date"], SHIFTS.index(a["shift"]), a["skill"], a["employee_id"]))

    gaps = [(d, s, k, solver.value(v)) for (d, s, k), v in slack.items() if solver.value(v) > 0]
    if gaps:
        week_load: dict[str, int] = {}
        day_busy = set()
        for a in assignments:
            week_load[a["employee_id"]] = week_load.get(a["employee_id"], 0) + 1
            day_busy.add((a["employee_id"], a["date"]))
        return {
            "week_start": week_start,
            "status": "infeasible",
            "uncovered": [
                {"date": d, "shift": s, "skill": k, "missing": n,
                 "candidates_not_used": _explain_gap(state, d, s, k, week_load, day_busy)}
                for d, s, k, n in gaps
            ],
        }

    # History is not re-judged: a frozen day may break a rule after the fact (e.g. someone
    # reported sick for yesterday). Only the days we planned must be valid.
    violations = [v for v in check_schedule(state, week_start, assignments)
                  if v.get("date") is None or v["date"] not in frozen_days]
    if violations:  # should never happen; keep the guarantee explicit
        return {"error": "solver produced an invalid schedule", "violations": violations}

    old = state.current.get(week_start, [])
    state.previous[week_start] = old
    state.current[week_start] = assignments
    shifts_per_employee = {}
    for a in assignments:
        shifts_per_employee[a["employee_id"]] = shifts_per_employee.get(a["employee_id"], 0) + 1
    return {
        "week_start": week_start,
        "status": "ok",
        "assignment_count": len(assignments),
        "changes_vs_previous": _diff(old, assignments),
        "shifts_per_employee": dict(sorted(shifts_per_employee.items())),
        "night_shift_spread": solver.value(max_n) - solver.value(min_n),
        "frozen_days": frozen_days,
    }
