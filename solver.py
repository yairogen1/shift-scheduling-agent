"""Tool: solve_schedule. CP-SAT model of the weekly shift problem.

Coverage is modelled with slack variables that carry a large penalty. If the best solution
still needs slack, the week is infeasible and the slack tells us exactly which requirements
cannot be covered, so the agent can explain it instead of guessing.
"""

from __future__ import annotations

from datetime import date, timedelta
from itertools import combinations

from ortools.sat.python import cp_model

from tools.availability import resolve_employee, typo_note
from tools.data import SHIFT_NAMES_HE, SHIFTS, SKILL_NAMES_HE, day_name, week_dates
from tools.state import SchedulingState
from tools.validate import before_cut, check_schedule, is_past, neighbour_rest_blocks

SLACK_PENALTY = 10_000
PIN_PENALTY = 1_000  # an earlier request is dropped only when a rule or a gap forces it
CHANGE_PENALTY = 10  # keep the new schedule close to the current one
# Fairness: minimize (max - min) night shifts among employees who can work nights. On a
# re-solve, moving one night costs at least 2 changes (20 > 3), so fairness only breaks ties
# there; it shapes the schedule when building a week from scratch.
FAIRNESS_PENALTY = 3


def _diff(old: list[dict], new: list[dict], names: dict[str, str]) -> dict:
    """What changed. Names and day names are included so the model never has to guess them
    (given ids only, one model made names up)."""
    key = lambda a: (a["date"], a["shift"], a["skill"], a["employee_id"])  # noqa: E731
    o, n = {key(a) for a in old}, {key(a) for a in new}
    as_dicts = lambda s: [  # noqa: E731
        {"date": d, "day": day_name(d), "shift": sh, "skill": sk, "employee_id": e,
         "name": names[e]} for d, sh, sk, e in sorted(s)]
    return {"added": as_dicts(n - o), "removed": as_dicts(o - n)}


def _by_slot(diff: dict) -> list[dict]:
    """The same changes, one entry per shift and skill: who left it and who entered it."""
    slots: dict[tuple, dict] = {}
    for kind, key in (("removed", "out"), ("added", "in")):
        for c in diff[kind]:
            k = (c["date"], SHIFTS.index(c["shift"]), c["skill"])
            slot = slots.setdefault(k, {"date": c["date"], "day": c["day"], "shift": c["shift"],
                                        "skill": c["skill"], "out": [], "in": []})
            slot[key].append(f"{c['name']} ({c['employee_id']})")
    for s in slots.values():  # a ready line, so the date and the day are never paired by hand
        people = [f"{he}: {', '.join(s[key])}"
                  for key, he in (("out", "יצאו"), ("in", "נכנסו")) if s[key]]
        s["text"] = (f"{s['day']} {s['date']}, {SHIFT_NAMES_HE[s['shift']]}, "
                     f"{SKILL_NAMES_HE[s['skill']]}. {'; '.join(people)}")
    return [slots[k] for k in sorted(slots)]


def _pin_problems(state: SchedulingState, pins: list[dict], frozen: list[dict],
                  blocked: set[tuple[str, str, str]]) -> list[dict]:
    """Which rule the pins themselves break, and which of them are involved."""
    out = []

    def add(rule: str, detail: str, involved: list[dict]) -> None:
        out.append({"rule": rule, "detail": detail, "pins": [
            {**p, "name": state.employee(p["employee_id"])["name"]} for p in involved]})

    slots = lambda rows: {(r["date"], r["shift"]) for r in rows}  # noqa: E731
    for eid in dict.fromkeys(p["employee_id"] for p in pins):
        mine = [p for p in pins if p["employee_id"] == eid]
        fixed = [a for a in frozen if a["employee_id"] == eid]
        taken = slots(mine) | slots(fixed)
        for day in sorted({p["date"] for p in mine}):
            if sum(d == day for d, _ in taken) > 1:
                add("one_shift_per_day", f"more than one shift on {day}",
                    [p for p in mine if p["date"] == day])
        limit = state.employee(eid)["max_shifts_per_week"]
        if len(taken) > limit:
            add("max_shifts_per_week", f"{len(taken)} shifts, the weekly maximum is {limit}", mine)
        for p in mine:
            before = (date.fromisoformat(p["date"]) - timedelta(days=1)).isoformat()
            if p["shift"] == "morning" and (before, "night") in taken:
                add("rest_after_night", f"morning of {p['date']} right after a night shift",
                    [q for q in mine if (q["date"], q["shift"]) in
                     {(before, "night"), (p["date"], "morning")}])
            elif (eid, p["date"], p["shift"]) in blocked:
                add("rest_after_night", "conflicts with a shift in the neighbouring week", [p])
    req = state.dataset.requirements
    for day, shift in sorted(slots(pins)):
        here = list({p["employee_id"]: p for p in pins
                     if (p["date"], p["shift"]) == (day, shift)}.values())
        need = req[(req["date"] == day) & (req["shift"] == shift)]
        for n in range(1, len(need) + 1):
            for skills in combinations(need["skill"], n):  # people who can only do `skills`
                only = [p for p in here
                        if set(state.employee(p["employee_id"])["skills"]) <= set(skills)]
                places = int(need[need["skill"].isin(skills)]["count"].sum())
                if len(only) > places and not any(
                        x["rule"] == "too_many_people" and x["pins"][0]["date"] == day
                        and x["pins"][0]["shift"] == shift for x in out):
                    add("too_many_people", f"{len(only)} people for {places} places "
                        f"({', '.join(skills)}) on {day} {shift}", only)
    return out


def _explain_gap(state: SchedulingState, day: str, shift: str, skill: str,
                 week_load: dict[str, int], day_busy: dict[tuple[str, str], dict]) -> list[dict]:
    """Who has the skill but could not be used, and why. Feeds the agent's suggestion."""
    out = []
    for e in state.dataset.employees.itertuples():
        if skill not in e.skills.split(";"):
            continue
        item = {"employee_id": e.employee_id, "name": e.name}
        if not state.is_available(e.employee_id, day, shift):
            item["reason"] = "not available"
        elif (e.employee_id, day) in day_busy:
            item["reason"] = "already works another shift that day"
            item["works"] = day_busy[e.employee_id, day]  # which one, so nobody has to guess
        elif week_load.get(e.employee_id, 0) >= e.max_shifts_per_week:
            item["reason"] = f"already at weekly maximum ({e.max_shifts_per_week})"
        else:
            item["reason"] = "blocked by the rest rule (night before / morning after)"
        out.append(item)
    return out


def day_shortages(state: SchedulingState, gaps: list[tuple], past,
                   busy_open_day: set[tuple[str, str]]) -> list[dict]:
    """For each day and skill with a gap: are there simply fewer people than slots?

    One shift per day means one person fills at most one slot of a day, so if the day needs
    more slots of a skill than people with that skill are available that day, no reshuffle can
    help: only making someone available can. Listed only when the count really falls short
    (a necessary condition; the weekly maximum and the rest rule can make it worse).

    Mid-day, only the shifts that have not started count (`past(day, shift)` is False), and
    whoever already worked a shift that day (`busy_open_day`) is not available for another.
    """
    req = state.dataset.requirements
    emps = state.dataset.employees
    out = []
    for day, skill in sorted({(d, k) for d, _, k, _ in gaps}):
        open_shifts = [sh for sh in SHIFTS if not past(day, sh)]
        slots = int(req[(req["date"] == day) & (req["skill"] == skill)
                        & req["shift"].isin(open_shifts)]["count"].sum())
        available = sorted(
            (e.employee_id, e.name) for e in emps.itertuples()
            if skill in e.skills.split(";") and (e.employee_id, day) not in busy_open_day
            and any(state.is_available(e.employee_id, day, sh) for sh in open_shifts))
        if slots > len(available):
            out.append({"date": day, "day": day_name(day), "skill": skill, "slots": slots,
                        "people_available": len(available), "short_by": slots - len(available),
                        "available": [{"employee_id": i, "name": n} for i, n in available]})
    return out


def solve_schedule(state: SchedulingState, week_start: str, pins: list[dict] | None = None,
                   restore_approved: bool = False, time_limit_s: float = 10.0,
                   fairness_weight: int = FAIRNESS_PENALTY,
                   freeze_before: str | None = None, freeze_shift: str | None = None) -> dict:
    """Build a schedule for the week.

    pins: optional list of {"employee_id", "date", "shift"} that must be in the schedule
          (e.g. "put Moshe on Tuesday morning"). employee_id also takes a name, looked up like
          in the other tools (ambiguous or unknown: an error, nothing is built), so the model
          need not guess an id; `pinned` says who was really placed. They are remembered: later
          solves keep them when they can and list the ones they could not keep in `dropped_pins`.
    restore_approved: undo. Stay close to the approved schedule instead of the current one, and
          forget earlier pins. Happens by itself (pins kept) after an absence is cancelled.
    fairness_weight: weight of the night-spread term; 0 turns it off (experiments only, not
          exposed to the agent).
    freeze_before, freeze_shift: the cut between what already happened and what may change.
          Days before `freeze_before`, and shifts of that day before `freeze_shift` (the next
          shift to start; morning < evening < night), are kept exactly as they are. They still
          count toward the weekly maximum, one shift per day and the rest rule. Default:
          state.today and state.now_shift. Not exposed to the agent, so the model cannot
          rewrite the past.
    """
    if week_start not in state.dataset.weeks:
        return {"error": f"no data for week {week_start}. Known weeks: {state.dataset.weeks}"}
    week_days = week_dates(week_start)
    if freeze_before is None:
        freeze, now_shift = state.today, state.now_shift
    else:
        freeze, now_shift = freeze_before, freeze_shift
    if freeze is not None:
        try:
            date.fromisoformat(freeze)
        except (TypeError, ValueError):
            return {"error": f"freeze_before must be an ISO date, got {freeze!r}"}
    if now_shift is not None and now_shift not in SHIFTS:
        return {"error": f"now_shift must be one of {', '.join(SHIFTS)}, got {now_shift!r}"}

    def past(day: str, shift: str | None) -> bool:
        return before_cut(day, shift, freeze, now_shift)

    frozen_days = [d for d in week_days if past(d, None)]
    days = [d for d in week_days if d not in frozen_days]  # the days we may still plan
    if not days:
        return {"error": f"every day of week {week_start} is before {freeze}: nothing left to plan"}
    # Shifts of the cut day that already started (the rest of that day is still open).
    frozen_shifts = [{"date": d, "shift": s} for d in days for s in SHIFTS if past(d, s)]
    frozen = [a for a in state.current.get(week_start, []) if past(a["date"], a["shift"])]
    frozen_load: dict[str, int] = {}
    for a in frozen:
        frozen_load[a["employee_id"]] = frozen_load.get(a["employee_id"], 0) + 1
    busy_open_day = {(a["employee_id"], a["date"]) for a in frozen if a["date"] in days}
    emps = state.dataset.employees.to_dict("records")
    req = state.dataset.requirements
    req = req[req["date"].isin(days)]
    req = req[[not past(d, s) for d, s in zip(req["date"], req["shift"], strict=True)]]
    pins = list(pins) if isinstance(pins, list) else pins or []
    if not isinstance(pins, list) or not all(isinstance(p, dict) for p in pins):
        return {"error": "pins must be a list of {employee_id, date, shift}"}
    name_notes = []
    for i, p in enumerate(pins):
        who = p.get("employee_id")
        if not isinstance(who, str) or not who.strip():
            return {"error": f"unknown employee_id in pins: {who}"}
        e = resolve_employee(state, who)
        if e.get("error") in ("ambiguous_name", "unknown_name"):
            return e  # with the candidates, so the agent asks the user
        if "error" in e:
            return {"error": f"unknown employee_id in pins: {who}"}
        if "resolved_from" in e:
            name_notes.append(typo_note(who, e["name"]))
        p = pins[i] = {**p, "employee_id": e["employee_id"]}
        if p.get("date") in frozen_days:
            return {"error": f"pin on {p['date']}, a day that already happened (frozen): {p}"}
        if p.get("date") in days and past(p["date"], p.get("shift")):
            return {"error": f"pin on {p['date']} {p.get('shift')}, a shift that already "
                             f"started (frozen): {p}"}
        if p.get("date") not in days or p.get("shift") not in SHIFTS:
            return {"error": f"pin outside week {week_start} or bad shift: {p}"}

    m = cp_model.CpModel()
    x = {}  # (eid, day, shift, skill) -> bool
    for e in emps:
        for day in days:
            for sh in SHIFTS:
                if past(day, sh) or not state.is_available(e["employee_id"], day, sh):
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
            already = 1 if (eid, day) in busy_open_day else 0  # worked a frozen shift today
            m.add(sum(v for sh in SHIFTS for v in works(eid, day, sh)) + already <= 1)
            if i + 1 < len(days):
                m.add(sum(works(eid, day, "night")) + sum(works(eid, days[i + 1], "morning")) <= 1)
        frozen_nights = sum(1 for a in frozen if a["employee_id"] == eid and a["shift"] == "night")
        nights[eid] = frozen_nights + sum(
            v for (ee, d, s, _), v in x.items() if ee == eid and s == "night")

    # Rest rule from a frozen night into the next morning, when that morning is still open.
    for a in frozen:
        if a["shift"] == "night":
            nxt = (date.fromisoformat(a["date"]) + timedelta(days=1)).isoformat()
            if nxt in days:
                m.add(sum(works(a["employee_id"], nxt, "morning")) == 0)

    # Rule 3 across the week boundary, against the neighbouring weeks' published schedules.
    night_before, morning_after = neighbour_rest_blocks(state, week_start)
    for eid in night_before if not frozen_days else ():
        m.add(sum(works(eid, days[0], "morning")) == 0)
    for eid in morning_after:
        m.add(sum(works(eid, days[-1], "night")) == 0)

    asked = {(p["employee_id"], p["date"]) for p in pins}
    kept_pins = [] if restore_approved else [  # a newer pin for the same day replaces the old one
        p for p in state.pins.get(week_start, []) if (p["employee_id"], p["date"]) not in asked]
    broken = {}
    for i, p in enumerate(kept_pins):
        if not past(p["date"], p["shift"]):
            broken[i] = 1 - sum(works(p["employee_id"], p["date"], p["shift"]))

    infeasible_pins = []
    for p in pins:
        vs = works(p["employee_id"], p["date"], p["shift"])
        if not vs:
            infeasible_pins.append({**p, "name": state.employee(p["employee_id"])["name"],
                                    "reason": "employee is not available in that slot"})
        else:
            m.add(sum(vs) == 1)
    if infeasible_pins:
        return {"week_start": week_start, "status": "infeasible", "pin_conflicts": infeasible_pins}

    undo = restore_approved or week_start in state.undo_weeks
    reference = (undo and state.approved.get(week_start)) or state.current.get(week_start, [])
    current = {(a["employee_id"], a["date"], a["shift"], a["skill"]) for a in reference}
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
               + PIN_PENALTY * sum(broken.values())
               + fairness_weight * (max_n - min_n))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    # The same request must give the same schedule: several workers race, and a wall-clock limit
    # depends on the machine. One worker, with strong linear relaxations (level 2) so that it
    # proves the optimum in 2 seconds at most (110 random cases) and never meets the limit.
    solver.parameters.num_workers = 1
    solver.parameters.linearization_level = 2
    solver.parameters.random_seed = 0
    status = solver.solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if status == cp_model.UNKNOWN:
            return {"error": f"the solver found no answer in {time_limit_s} seconds; try again"}
        # Coverage is soft, so only the pins can make the model infeasible.
        blocked = ({(e, days[0], "morning") for e in night_before if not frozen_days}
                   | {(e, days[-1], "night") for e in morning_after})
        problems = _pin_problems(state, pins, frozen, blocked)
        return {"week_start": week_start, "status": "infeasible",
                "pin_conflicts": problems or [{"rule": "combination", "pins": pins, "detail":
                                               "the pins cannot all hold together"}]}

    assignments = frozen + [{"date": d, "shift": s, "skill": k, "employee_id": e}
                            for (e, d, s, k), v in x.items() if solver.value(v)]
    assignments.sort(
        key=lambda a: (a["date"], SHIFTS.index(a["shift"]), a["skill"], a["employee_id"]))

    gaps = [(d, s, k, solver.value(v)) for (d, s, k), v in slack.items() if solver.value(v) > 0]
    if gaps:
        week_load: dict[str, int] = {}
        day_busy: dict[tuple[str, str], dict] = {}
        for a in assignments:
            week_load[a["employee_id"]] = week_load.get(a["employee_id"], 0) + 1
            day_busy[a["employee_id"], a["date"]] = {"date": a["date"], "shift": a["shift"],
                                                     "skill": a["skill"]}
        return {
            "week_start": week_start,
            "status": "infeasible",
            "day_shortages": day_shortages(state, gaps, past, busy_open_day),
            "uncovered": [
                {"date": d, "day": day_name(d), "shift": s, "skill": k, "missing": n,
                 "candidates_not_used": _explain_gap(state, d, s, k, week_load, day_busy)}
                for d, s, k, n in gaps
            ],
        }

    # History is not re-judged: a frozen shift may break a rule after the fact (e.g. someone
    # reported sick for this morning). Only what we planned must be valid.
    violations = [v for v in check_schedule(state, week_start, assignments)
                  if not is_past(v, freeze, now_shift)]
    if violations:  # should never happen; keep the guarantee explicit
        return {"error": "solver produced an invalid schedule", "violations": violations}

    old = state.current.get(week_start, [])
    state.previous[week_start] = old
    state.current[week_start] = assignments
    names = {e["employee_id"]: e["name"] for e in emps}
    dropped = [{**p, "name": names[p["employee_id"]]} for i, p in enumerate(kept_pins)
               if i in broken and solver.value(broken[i])]
    state.pins[week_start] = [p for p in kept_pins
                              if (p["employee_id"], p["date"], p["shift"]) not in
                              {(d["employee_id"], d["date"], d["shift"]) for d in dropped}] + pins
    state.undo_weeks.discard(week_start)
    vs_previous = _diff(old, assignments, names)
    vs_approved = _by_slot(_diff(state.approved.get(week_start, []), assignments, names))
    shifts_per_employee = dict.fromkeys(names, 0)
    for a in assignments:
        shifts_per_employee[a["employee_id"]] += 1
    return {
        "week_start": week_start,
        "status": "ok",
        "assignment_count": len(assignments),
        "changes_vs_previous": vs_previous,
        "changes_by_slot": _by_slot(vs_previous) if old else [],
        **({"changes_vs_approved": vs_approved, "identical_to_approved": not vs_approved}
           if state.approved.get(week_start) else {}),
        **({"pinned": [f"{names[p['employee_id']]} ({p['employee_id']}): {day_name(p['date'])} "
                       f"{p['date']}, {p['shift']}" for p in pins]} if pins else {}),
        **({"name_note": " ".join(name_notes)} if name_notes else {}),
        **({"dropped_pins": dropped} if dropped else {}),
        "shifts_per_employee": {f"{names[e]} ({e})": n
                                for e, n in sorted(shifts_per_employee.items())},
        "night_shift_spread": solver.value(max_n) - solver.value(min_n),
        "frozen_days": frozen_days,
        "frozen_shifts": frozen_shifts,
    }
