"""Classic CSP baseline: the weekly schedule as a constraint satisfaction problem, solved with
backtracking search as taught in "Foundations of AI", lesson 4 (Dr. Landa), without any
language model. Names follow the lesson's pseudocode (RECURSIVE-BACKTRACKING,
SELECT-UNASSIGNED-VARIABLE, ORDER-DOMAIN-VALUES) and its simulator's counters.

Why a CSP: this is an identification problem (only the final schedule matters, not the order
it was filled in), and the lesson lists shift rostering as a real-world CSP.

Formulation (class ShiftCSP)
- Variables: one per required position, (date, shift, skill, k) for k < count.
- Domains: employees who have the skill and are available in that slot (node consistency:
  the unary constraints are applied once, before the search).
- Constraints (the README rules, the same ones `check_schedule` enforces):
  at most one shift per employee per day; at most `max_shifts_per_week`; no morning right
  after a night, inside the week and against the neighbouring weeks' published schedules.
  Symmetry breaking: the k positions of one slot are interchangeable, so their employee ids
  must increase (this removes count! equivalent orderings and is not a scheduling rule).
- Constraint graph: the binary constraints are arcs (different employees on the same day, the
  night -> next-morning rest rule, the order inside a slot). The weekly maximum involves many
  variables at once, so it is filtered forward-checking style: an employee who reached the
  maximum is removed from every other domain.
- Filtering: forward checking (revise the neighbours of the variable just assigned) or arc
  consistency (AC-3: keep revising until no arc changes). Ordering: MRV for the variable, LCV
  for the value.
- Mid-week repair (freeze_before, default state.today): days before it already happened. They
  get no variables; their assignments are kept as they are and still count toward the weekly
  maximum and the rest rule into the first day that is planned (as in solve_schedule).
- Counters, as in the lesson's simulator: steps = assignments made; backtracks = a variable
  ran out of values and the search went back; dead ends = filtering emptied a domain, so the
  value was rejected before going deeper.

Unlike the CP-SAT tool it optimises nothing (no stability, no fairness) and returns only
"no solution" when infeasible, without saying which requirement cannot be covered.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict, deque
from datetime import date, timedelta

from tools.data import week_dates
from tools.state import SchedulingState
from tools.validate import neighbour_rest_blocks

Var = tuple[str, str, str, int]  # (date, shift, skill, k)
Domains = dict[Var, list[str]]


class _Timeout(Exception):
    pass


def _next_day(day: str, delta: int = 1) -> str:
    return (date.fromisoformat(day) + timedelta(days=delta)).isoformat()


class ShiftCSP:
    """Variables, domains and constraints of one week. Filtering methods return new domains
    (or None when a domain becomes empty) and never modify their input."""

    def __init__(self, state: SchedulingState, week_start: str, freeze_before: str | None = None):
        week = week_dates(week_start)
        frozen_days = [d for d in week if freeze_before and d < freeze_before]
        days = [d for d in week if d not in frozen_days]  # the days we may still plan
        self.frozen = [a for a in state.current.get(week_start, []) if a["date"] in frozen_days]
        self.frozen_load = Counter(a["employee_id"] for a in self.frozen)
        req = state.dataset.requirements
        req = req[req["date"].isin(days)]
        emps = state.dataset.employees
        self.max_shifts = dict(zip(emps.employee_id, emps.max_shifts_per_week, strict=True))
        skills = {e.employee_id: set(e.skills.split(";")) for e in emps.itertuples()}
        night_before, morning_after = neighbour_rest_blocks(state, week_start)
        if frozen_days:  # the rest rule into the first planned day comes from the last frozen night
            night_before = {a["employee_id"] for a in self.frozen
                            if a["date"] == frozen_days[-1] and a["shift"] == "night"}

        self.variables: list[Var] = [(r.date, r.shift, r.skill, k)
                                     for r in req.itertuples() for k in range(int(r.count))]
        self.domains: Domains = {}
        for v in self.variables:  # node consistency: skill, availability, rest, frozen load
            d, sh, sk, _ = v
            self.domains[v] = sorted(
                eid for eid in skills
                if sk in skills[eid] and state.is_available(eid, d, sh)
                and self.frozen_load[eid] < self.max_shifts[eid]
                and not (sh == "morning" and d == days[0] and eid in night_before)
                and not (sh == "night" and d == days[-1] and eid in morning_after))

        # arcs[v] = [(u, rel)]: rel 0 values differ; +1 value(v) < value(u); -1 value(v) > value(u)
        by_date: dict[str, list[Var]] = defaultdict(list)
        for v in self.variables:
            by_date[v[0]].append(v)
        self.arcs: dict[Var, list[tuple[Var, int]]] = {v: [] for v in self.variables}
        for v in self.variables:
            d, sh, _, k = v
            for u in by_date[d]:
                if u != v:
                    self.arcs[v].append((u, (1 if u[3] > k else -1) if u[:3] == v[:3] else 0))
            if sh == "night":
                self.arcs[v] += [(u, 0) for u in by_date[_next_day(d)] if u[1] == "morning"]
            if sh == "morning":
                self.arcs[v] += [(u, 0) for u in by_date[_next_day(d, -1)] if u[1] == "night"]

    @staticmethod
    def supported(x: str, rel: int, other: list[str]) -> bool:
        """Does value x of Xi have a partner in Xj's domain `other` under relation rel?"""
        if rel == 0:
            return not (len(other) == 1 and other[0] == x)
        return max(other) > x if rel == 1 else min(other) < x

    def _assign(self, dom: Domains, v: Var, eid: str, load: dict[str, int],
                assigned: set[Var]) -> Domains | None:
        """Set v = eid and apply the weekly maximum (the non-binary constraint)."""
        out = dict(dom)
        out[v] = [eid]
        if load.get(eid, 0) + 1 >= self.max_shifts[eid]:
            for u in self.variables:
                if u != v and u not in assigned and eid in out[u]:
                    out[u] = [x for x in out[u] if x != eid]
                    if not out[u]:
                        return None
        return out

    def forward_check(self, dom: Domains, v: Var, eid: str, load: dict[str, int],
                      assigned: set[Var]) -> Domains | None:
        """Forward checking: revise only the unassigned neighbours of v against v = eid."""
        out = self._assign(dom, v, eid, load, assigned)
        if out is None:
            return None
        for u, rel in self.arcs[v]:
            if u not in assigned:
                kept = [x for x in out[u] if self.supported(x, -rel, [eid])]
                if not kept:
                    return None
                out[u] = kept
        return out

    def ac3(self, dom: Domains, queue: deque | None = None) -> Domains | None:
        """AC-3: revise arcs until none changes. Revising Xi against Xj removes the values of Xi
        with no partner in Xj; when Xi shrinks, the arcs pointing at Xi go back on the queue.
        With no queue, starts from every arc (the check before the search)."""
        out = dict(dom)
        if queue is None:
            queue = deque((v, u, rel) for v in self.variables for u, rel in self.arcs[v])
        while queue:
            xi, xj, rel = queue.popleft()
            kept = [x for x in out[xi] if self.supported(x, rel, out[xj])]
            if len(kept) < len(out[xi]):
                if not kept:
                    return None
                out[xi] = kept
                queue.extend((xk, xi, -r) for xk, r in self.arcs[xi] if xk != xj)
        return out

    def maintain_arc_consistency(self, dom: Domains, v: Var, eid: str, load: dict[str, int],
                                 assigned: set[Var]) -> Domains | None:
        """MAC: after v = eid, run AC-3 from the arcs pointing at everything that changed."""
        out = self._assign(dom, v, eid, load, assigned)
        if out is None:
            return None
        changed = [u for u in self.variables if out[u] is not dom[u]]
        return self.ac3(out, deque((w, u, -r) for u in changed for w, r in self.arcs[u]))


def solve_csp(state: SchedulingState, week_start: str, *, mrv: bool = True,
              forward_checking: bool = True, lcv: bool = True,
              arc_consistency: bool = False, time_limit_s: float = 30.0,
              freeze_before: str | None = None) -> dict:
    """Find any schedule that satisfies every rule. Never modifies `state`.

    arc_consistency=True uses AC-3 (MAC) instead of forward checking.
    freeze_before: ISO date (default state.today); days before it are kept as they are and only
    the rest of the week is searched. Unlike solve_schedule, the planned days are rebuilt from
    scratch: nothing keeps them close to the current schedule.
    Returns status "ok" (with assignments), "infeasible" (the search space was exhausted) or
    "timeout", plus the counters: variables, steps, backtracks, dead_ends, seconds.
    """
    if week_start not in state.dataset.weeks:
        return {"error": f"no data for week {week_start}. Known weeks: {state.dataset.weeks}"}
    freeze = freeze_before if freeze_before is not None else state.today
    if freeze is not None:
        try:
            date.fromisoformat(freeze)
        except (TypeError, ValueError):
            return {"error": f"freeze_before must be an ISO date, got {freeze!r}"}
        if freeze > week_dates(week_start)[-1]:
            return {"error": f"every day of week {week_start} is before {freeze}: "
                             "nothing left to plan"}
    t0 = time.perf_counter()
    csp = ShiftCSP(state, week_start, freeze)
    variables = csp.variables
    stats = {"steps": 0, "backtracks": 0, "dead_ends": 0}
    assignment: dict[Var, str] = {}
    load: dict[str, int] = dict(csp.frozen_load)  # frozen days count toward the maximum
    works: dict[tuple[str, str], str] = {(a["employee_id"], a["date"]): a["shift"]
                                         for a in csp.frozen}  # (employee, date) -> shift

    def consistent(v: Var, eid: str) -> bool:
        d, sh, sk, k = v
        if (eid, d) in works or load.get(eid, 0) >= csp.max_shifts[eid]:
            return False
        if sh == "morning" and works.get((eid, _next_day(d, -1))) == "night":
            return False
        if sh == "night" and works.get((eid, _next_day(d))) == "morning":
            return False
        prev = assignment.get((d, sh, sk, k - 1))
        nxt = assignment.get((d, sh, sk, k + 1))
        return (prev is None or prev < eid) and (nxt is None or eid < nxt)

    def select_unassigned_variable(current: Domains) -> Var:
        unassigned = [v for v in variables if v not in assignment]
        if not mrv:
            return unassigned[0]  # static order: as the requirements are listed
        return min(unassigned, key=lambda v: len(current[v]))

    def order_domain_values(v: Var, current: Domains) -> list[str]:
        values = list(current[v])
        if lcv:  # least constraining value: removes the fewest options from the others
            assigned = set(assignment)

            def removed(x: str) -> int:
                after = csp.forward_check(current, v, x, load, assigned)
                if after is None:
                    return 10**9
                return sum(len(current[u]) - len(after[u]) for u in variables
                           if u != v and u not in assigned)

            values.sort(key=removed)
        return values

    def recursive_backtracking(current: Domains) -> bool:
        if time.perf_counter() - t0 > time_limit_s:
            raise _Timeout
        if len(assignment) == len(variables):
            return True
        v = select_unassigned_variable(current)
        for eid in order_domain_values(v, current):
            if not consistent(v, eid):
                continue
            stats["steps"] += 1
            if arc_consistency:
                nxt = csp.maintain_arc_consistency(current, v, eid, load, set(assignment))
            elif forward_checking:
                nxt = csp.forward_check(current, v, eid, load, set(assignment))
            else:
                nxt = current
            if nxt is None:
                stats["dead_ends"] += 1  # filtering emptied a domain: reject now
                continue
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
        start = csp.ac3(csp.domains) if arc_consistency else csp.domains
        # with AC-3, arc consistency alone may already prove there is no solution
        found = start is not None and recursive_backtracking(start)
        status = "ok" if found else "infeasible"
    except _Timeout:
        status = "timeout"
    assignments = (sorted(csp.frozen + [{"date": d, "shift": sh, "skill": sk, "employee_id": eid}
                                        for (d, sh, sk, _), eid in assignment.items()],
                          key=lambda a: (a["date"], a["shift"], a["skill"], a["employee_id"]))
                   if status == "ok" else [])
    return {
        "week_start": week_start, "status": status, "assignments": assignments,
        "variables": len(variables), "steps": stats["steps"], "backtracks": stats["backtracks"],
        "dead_ends": stats["dead_ends"],
        "seconds": round(time.perf_counter() - t0, 4),
        "heuristics": {"mrv": mrv, "forward_checking": forward_checking, "lcv": lcv,
                       "arc_consistency": arc_consistency},
    }
