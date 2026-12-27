"""Week simulation and Monte Carlo for the stochastic edge cases (requirement 2, tasks C3 + C4).

A week is played day by day. Each morning "today" moves forward (days before it are history and
stay frozen), the day's events are drawn with sim/events.py against the schedule as it is now,
and every event is handed to one method:

- cpsat:        apply the event, then solve_schedule (the agent's CP-SAT tool, minimum changes).
- backtracking: apply the event, then the classic CSP (baselines/csp_backtracking.py), which
                rebuilds the days from today on and keeps nothing close to the current schedule.
- agent:        the LLM agent gets the manager's Hebrew message and must handle it with its tools.

Ground truth for every event comes from CP-SAT on a copy of the state: is there a valid schedule
at all, and how few assignments must change. An event is handled correctly when
- a valid schedule exists and the method leaves a valid schedule (days from today on), or
- none exists and the method says so (solver status "infeasible"), without inventing one.

A week without a published schedule (week 2 in the data) is first planned by CP-SAT.
The week then continues from the method's schedule when it repaired the event, and otherwise
from the ground truth (the manager fixes it by hand), so one failure does not spoil every later
event. When no valid schedule exists, the manager accepts the shortage: the uncovered positions
are taken off the requirements for the rest of the week, and CP-SAT plans the rest.

Events are drawn against each method's own schedule, so with the same seed the first day is
identical for every method and later days can differ (a different worker may be on a shift).
"""

from __future__ import annotations

import copy
import random
import statistics
import time
from dataclasses import dataclass
from typing import Any

from agent.loop import run_agent
from agent.prompt import build_system_prompt
from baselines.csp_backtracking import solve_csp
from eval.report import wilson
from sim.events import apply_event, sample_day_events
from tools.data import Dataset, load_dataset, week_dates
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import before_cut, check_schedule, is_past

METHODS = ("cpsat", "backtracking", "agent")
OUTCOMES = ("repaired", "reported_infeasible", "failed", "provider_error")
AGENT_INSTRUCTION = " תעדכן/י את הזמינות ותתקן/י את הסידור של השבוע מהיום והלאה."


@dataclass
class AgentSetup:
    """What the agent method needs: an OpenAI-compatible client and a model id."""
    client: Any
    model: str
    max_steps: int = 8


def _key(a: dict) -> tuple:
    return a["date"], a["shift"], a["skill"], a["employee_id"]


def changed_count(before: list[dict], after: list[dict], today: str,
                  now_shift: str | None = None) -> int:
    """Assignments from the cut on (`today`, `now_shift`) that were in `before` and are gone
    in `after`."""
    new = {_key(a) for a in after}
    return sum(1 for a in before
               if not before_cut(a["date"], a["shift"], today, now_shift) and _key(a) not in new)


def past_changed(before: list[dict], after: list[dict], today: str,
                 now_shift: str | None = None) -> int:
    """Assignments before the cut that differ between the two schedules (must stay 0)."""
    def past(s):
        return {_key(a) for a in s if before_cut(a["date"], a["shift"], today, now_shift)}
    return len(past(before) ^ past(after))


def live_violations(state: SchedulingState, week_start: str) -> list[dict]:
    """Rule violations of the current schedule, without what already happened."""
    today = state.today or week_dates(week_start)[0]
    return [v for v in check_schedule(state, week_start, state.current.get(week_start, []))
            if not is_past(v, today, state.now_shift)]


def _accept_shortage(state: SchedulingState, uncovered: list[dict]) -> None:
    """The manager accepts that these positions stay empty: lower their required count."""
    req = state.dataset.requirements
    for u in uncovered:
        mask = ((req["date"] == u["date"]) & (req["shift"] == u["shift"])
                & (req["skill"] == u["skill"]))
        req.loc[mask, "count"] = req.loc[mask, "count"] - u["missing"]


def _ground_truth(state: SchedulingState, week_start: str,
                  event: dict) -> tuple[SchedulingState, dict]:
    truth = copy.deepcopy(state)
    apply_event(truth, event)
    first = solve_schedule(truth, week_start)
    info = {"feasible": first.get("status") == "ok", "uncovered": []}
    if not info["feasible"]:
        info["uncovered"] = [{k: u[k] for k in ("date", "shift", "skill", "missing")}
                             for u in first.get("uncovered", [])]
        _accept_shortage(truth, info["uncovered"])
        second = solve_schedule(truth, week_start)
        if second.get("status") != "ok":
            raise RuntimeError(f"no schedule even after accepting the shortage: {second}")
    return truth, info


def handle_event(state: SchedulingState, week_start: str, event: dict, method: str, *,
                 agent: AgentSetup | None = None,
                 csp_time_limit_s: float = 10.0) -> tuple[SchedulingState, dict]:
    """Hand one event to `method`. Returns the state the week continues from and a record.
    `state.today` must already be the event's day. `state` itself is not modified."""
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; expected one of {METHODS}")
    if method == "agent" and agent is None:
        raise ValueError("method 'agent' needs an AgentSetup")
    today, now_shift = state.today, state.now_shift
    before = list(state.current.get(week_start, []))
    truth, info = _ground_truth(state, week_start, event)

    work = copy.deepcopy(state)
    rec = {k: event[k] for k in ("type", "employee_id", "date", "message_he")}
    rec.update(method=method, feasible=info["feasible"], uncovered=info["uncovered"],
               truth_changes=changed_count(before, truth.current[week_start], today, now_shift),
               requests=0, status=None, error_kind=None)
    t0 = time.perf_counter()
    if method == "cpsat":
        apply_event(work, event)
        res = solve_schedule(work, week_start)
        rec["status"] = res.get("status") or "error"
        reported_infeasible = rec["status"] == "infeasible"
    elif method == "backtracking":
        apply_event(work, event)
        res = solve_csp(work, week_start, time_limit_s=csp_time_limit_s)
        rec["status"] = res.get("status") or "error"
        rec["csp_steps"] = res.get("steps")
        if rec["status"] == "ok":
            work.previous[week_start] = before
            work.current[week_start] = res["assignments"]
        reported_infeasible = rec["status"] == "infeasible"
    else:
        prompt = build_system_prompt(today, work.dataset.weeks, now_shift)
        result, _ = run_agent(agent.client, agent.model, work, prompt, [],
                              event["message_he"] + AGENT_INSTRUCTION, max_steps=agent.max_steps)
        rec["requests"] = result.requests
        rec["error_kind"] = result.error_kind
        rec["tools"] = [s.name for s in result.steps]
        rec["tool_calls"] = [{"name": s.name, "arguments": s.arguments,
                              "status": s.result.get("status"), "error": s.result.get("error")}
                             for s in result.steps]
        rec["answer"] = result.answer
        solves = [s.result for s in result.steps if s.name == "solve_schedule"]
        rec["status"] = (solves[-1].get("status") or "error") if solves else "no_solve"
        reported_infeasible = any(r.get("status") == "infeasible" for r in solves)
        apply_event(work, event)  # what really happened, whatever the agent understood
    rec["seconds"] = round(time.perf_counter() - t0, 4)

    after = work.current.get(week_start, [])
    rec["changes"] = changed_count(before, after, today, now_shift)
    rec["past_changed"] = past_changed(before, after, today, now_shift)
    rec["valid"] = not live_violations(work, week_start)
    if rec["error_kind"] in ("rate_limit", "auth", "connection", "provider"):
        rec["outcome"] = "provider_error"
    elif info["feasible"]:
        rec["outcome"] = "repaired" if rec["valid"] and not rec["past_changed"] else "failed"
    else:
        rec["outcome"] = "reported_infeasible" if reported_infeasible else "failed"
    return (work if rec["outcome"] == "repaired" else truth), rec


def simulate_week(week_start: str, seed: int, method: str, *, rates: dict | None = None,
                  agent: AgentSetup | None = None, csp_time_limit_s: float = 10.0,
                  dataset: Dataset | None = None) -> dict:
    """Play one week with one method. The same seed and method always give the same result
    (for the agent: the same events, as long as the model answers the same way)."""
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; expected one of {METHODS}")
    state = SchedulingState.fresh(copy.deepcopy(dataset or load_dataset()))
    if week_start not in state.dataset.weeks:
        raise ValueError(f"no data for week {week_start}. Known weeks: {state.dataset.weeks}")
    if not state.current.get(week_start):  # no published schedule (week 2): CP-SAT plans it
        if solve_schedule(state, week_start).get("status") != "ok":
            raise RuntimeError(f"week {week_start} has no valid starting schedule")
    rng = random.Random(seed)
    events = []
    for day in week_dates(week_start):
        state.today = day
        for event in sample_day_events(state, week_start, day, rng, rates):
            state, rec = handle_event(state, week_start, event, method, agent=agent,
                                      csp_time_limit_s=csp_time_limit_s)
            state.today = day
            events.append(rec)
            if rec["outcome"] == "provider_error":
                break
        if events and events[-1]["outcome"] == "provider_error":
            break
    correct = sum(e["outcome"] in ("repaired", "reported_infeasible") for e in events)
    return {"week_start": week_start, "seed": seed, "method": method, "events": events,
            "event_count": len(events), "correct": correct,
            "provider_error": any(e["outcome"] == "provider_error" for e in events),
            "success": correct == len(events)}


def monte_carlo(method: str, seeds: list[int], weeks: list[str] | None = None,
                **kwargs) -> list[dict]:
    """One simulated week per seed; seed s plays week weeks[s % len(weeks)]."""
    dataset = kwargs.pop("dataset", None) or load_dataset()
    weeks = weeks or dataset.weeks
    return [simulate_week(weeks[s % len(weeks)], s, method, dataset=dataset, **kwargs)
            for s in seeds]


def _avg(values: list, digits: int, f=statistics.mean) -> float | None:
    return round(f(values), digits) if values else None


def summarize(results: list[dict]) -> dict:
    """Aggregate simulated weeks of one method. Weeks cut short by the provider (429, no key)
    are left out and counted separately."""
    done = [w for w in results if not w["provider_error"]]
    events = [e for w in done for e in w["events"]]
    repaired = [e for e in events if e["outcome"] == "repaired"]
    c, r = sum(w["success"] for w in done), len(done)
    ec = sum(e["outcome"] in ("repaired", "reported_infeasible") for e in events)
    return {
        "weeks": r, "weeks_success": c, "weeks_ci": wilson(c, r),
        "provider_error_weeks": len(results) - r,
        "events": len(events), "events_correct": ec, "events_ci": wilson(ec, len(events)),
        "infeasible_events": sum(not e["feasible"] for e in events),
        "infeasible_reported": sum(e["outcome"] == "reported_infeasible" for e in events),
        "failed": sum(e["outcome"] == "failed" for e in events),
        "mean_changes": _avg([e["changes"] for e in repaired], 2),
        "mean_truth_changes": _avg([e["truth_changes"] for e in repaired], 2),
        "median_seconds": _avg([e["seconds"] for e in events], 3, statistics.median),
        "mean_requests": _avg([e["requests"] for e in events], 2),
        "by_type": {t: sum(e["type"] == t for e in events) for t in ("absence", "sick", "return")},
    }


def to_markdown(summaries: dict[str, dict]) -> str:
    """The Monte Carlo table for the report, one row per method."""
    lines = [
        "| method | weeks R | all events handled c/R | Wilson 95% | events | events handled "
        "| no valid schedule (reported) | failed | mean changes per repair (CP-SAT minimum) "
        "| median s per event | requests per event |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for method, s in summaries.items():
        lo, hi = s["weeks_ci"]
        mean_ch = ("n/a" if s["mean_changes"] is None
                   else f"{s['mean_changes']} ({s['mean_truth_changes']})")
        lines.append(
            f"| {method} | {s['weeks']} | {s['weeks_success']}/{s['weeks']} | [{lo:.2f}, {hi:.2f}] "
            f"| {s['events']} | {s['events_correct']}/{s['events']} "
            f"| {s['infeasible_events']} ({s['infeasible_reported']}) | {s['failed']} | {mean_ch} "
            f"| {s['median_seconds']} | {s['mean_requests']} |")
    return "\n".join(lines) + "\n"
