"""Classic CSP baseline: the weekly schedule as a constraint satisfaction problem, solved with
backtracking search as taught in "Foundations of AI", lesson 4 (Dr. Landa), without any
language model. Names follow the lesson's pseudocode (RECURSIVE-BACKTRACKING,
SELECT-UNASSIGNED-VARIABLE, ORDER-DOMAIN-VALUES) and its simulator's counters.

Why a CSP: this is an identification problem (only the final schedule matters, not the order
it was filled in), and the lesson lists shift rostering as a real-world CSP.

Formulation
- Variables: one per required position, (date, shift, skill, k) for k < count.
- Domains: employees who have the skill and are available in that slot (node consistency:
  the unary constraints are applied once, before the search).
- Constraints (the README rules, the same ones `check_schedule` enforces):
  at most one shift per employee per day; at most `max_shifts_per_week`; no morning right
  after a night, inside the week and against the neighbouring weeks' published schedules.
  Symmetry breaking: the k positions of one slot are interchangeable, so their employee ids
  must increase (this removes count! equivalent orderings and is not a scheduling rule).
- Search: backtracking (DFS + check constraints as you go) with optional filtering (forward
  checking) and ordering (MRV for the variable, LCV for the value).
- Counters, as in the lesson's simulator: steps = assignments made; backtracks = a variable
  ran out of values and the search went back; dead ends = forward checking emptied a domain,
  so the value was rejected before going deeper.

Unlike the CP-SAT tool it optimises nothing (no stability, no fairness) and returns only
"no solution" when infeasible, without saying which requirement cannot be covered.
"""

from __future__ import annotations

import time
from datetime import date, timedelta

from tools.data import week_dates
from tools.state import SchedulingState
from tools.validate import neighbour_rest_blocks

Var = tuple[str, str, str, int]  # (date, shift, skill, k)


class _Timeout(Exception):
    pass


def _next_day(day: str, delta: int = 1) -> str:
    return (date.fromisoformat(day) + timedelta(days=delta)).isoformat()


def solve_csp(state: SchedulingState, week_start: str, *, mrv: bool = True,
              forward_checking: bool = True, lcv: bool = True,
              time_limit_s: float = 30.0) -> dict:
    """Find any schedule that satisfies every rule. Never modifies `state`.

    Returns status "ok" (with assignments), "infeasible" (the search space was exhausted) or
    "timeout", plus the counters: variables, steps, backtracks, dead_ends, seconds.
    """
    if week_start not in state.dataset.weeks:
        return {"error": f"no data for week {week_start}. Known weeks: {state.dataset.weeks}"}
    t0 = time.perf_counter()
    days = week_dates(week_start)
    req = state.dataset.requirements
    req = req[req["date"].isin(days)]
    max_shifts = dict(zip(state.dataset.employees.employee_id,
                          state.dataset.employees.max_shifts_per_week, strict=True))
    skills = {e.employee_id: set(e.skills.split(";"))
              for e in state.dataset.employees.itertuples()}
    night_before, morning_after = neighbour_rest_blocks(state, week_start)

    variables: list[Var] = [(r.date, r.shift, r.skill, k)
                            for r in req.itertuples() for k in range(int(r.count))]
    domains: dict[Var, list[str]] = {}
    for v in variables:  # node consistency: skill, availability, cross-week rest
        d, sh, sk, _ = v
        domains[v] = sorted(
            eid for eid in skills
            if sk in skills[eid] and state.is_available(eid, d, sh)
            and not (sh == "morning" and d == days[0] and eid in night_before)
            and not (sh == "night" and d == days[-1] and eid in morning_after))

    stats = {"steps": 0, "backtracks": 0, "dead_ends": 0}
    assignment: dict[Var, str] = {}
    load: dict[str, int] = {}
    works: dict[tuple[str, str], str] = {}  # (employee, date) -> shift

    def consistent(v: Var, eid: str) -> bool:
        d, sh, sk, k = v
        if (eid, d) in works or load.get(eid, 0) >= max_shifts[eid]:
            return False
        if sh == "morning" and works.get((eid, _next_day(d, -1))) == "night":
            return False
        if sh == "night" and works.get((eid, _next_day(d))) == "morning":
            return False
        prev = assignment.get((d, sh, sk, k - 1))
        nxt = assignment.get((d, sh, sk, k + 1))
        return (prev is None or prev < eid) and (nxt is None or eid < nxt)

    def pruned_by(v: Var, eid: str, current: dict[Var, list[str]]) -> dict[Var, list[str]]:
        """Forward checking: the values that assigning eid to v removes from unassigned vars."""
        d, sh, sk, k = v
        at_max = load.get(eid, 0) + 1 >= max_shifts[eid]
        removed: dict[Var, list[str]] = {}
        for u, dom in current.items():
            if u in assignment or u == v:
                continue
            ud, ush, usk, uk = u
            gone = []
            for x in dom:
                same_slot_order = (ud, ush, usk) == (d, sh, sk) and (
                    (uk > k and x <= eid) or (uk < k and x >= eid))
                if x == eid and (at_max or ud == d
                                 or (sh == "night" and ush == "morning" and ud == _next_day(d))
                                 or (sh == "morning" and ush == "night"
                                     and ud == _next_day(d, -1))):
                    gone.append(x)
                elif same_slot_order:
                    gone.append(x)
            if gone:
                removed[u] = gone
        return removed

    def select_unassigned_variable(current: dict[Var, list[str]]) -> Var:
        unassigned = [v for v in variables if v not in assignment]
        if not mrv:
            return unassigned[0]  # static order: as the requirements are listed
        return min(unassigned, key=lambda v: len(current[v]))

    def order_domain_values(v: Var, current: dict[Var, list[str]]) -> list[str]:
        values = list(current[v])
        if lcv:  # least constraining value: removes the fewest options from the others
            values.sort(key=lambda x: sum(len(g) for g in pruned_by(v, x, current).values()))
        return values

    def recursive_backtracking(current: dict[Var, list[str]]) -> bool:
        if time.perf_counter() - t0 > time_limit_s:
            raise _Timeout
        if len(assignment) == len(variables):
            return True
        v = select_unassigned_variable(current)
        for eid in order_domain_values(v, current):
            if not consistent(v, eid):
                continue
            stats["steps"] += 1
            if forward_checking:
                removed = pruned_by(v, eid, current)
                if any(len(current[u]) == len(g) for u, g in removed.items()):
                    stats["dead_ends"] += 1  # a domain would become empty: reject now
                    continue
                nxt = {u: ([x for x in dom if x not in removed[u]] if u in removed else dom)
                       for u, dom in current.items()}
            else:
                nxt = current
            assignment[v] = eid
            load[eid] = load.get(eid, 0) + 1
            works[(eid, v[0])] = v[1]
            if recursive_backtracking(nxt):
                return True
            del assignment[v]
            load[eid] -= 1
            del works[(eid, v[0])]
        stats["backtracks"] += 1
        return False

    try:
        if time_limit_s <= 0:
            raise _Timeout
        found = recursive_backtracking(domains)
        status = "ok" if found else "infeasible"
    except _Timeout:
        status = "timeout"
    assignments = ([{"date": d, "shift": sh, "skill": sk, "employee_id": eid}
                    for (d, sh, sk, _), eid in sorted(assignment.items())]
                   if status == "ok" else [])
    return {
        "week_start": week_start, "status": status, "assignments": assignments,
        "variables": len(variables), "steps": stats["steps"], "backtracks": stats["backtracks"],
        "dead_ends": stats["dead_ends"],
        "seconds": round(time.perf_counter() - t0, 4),
        "heuristics": {"mrv": mrv, "forward_checking": forward_checking, "lcv": lcv},
    }
