"""LLM-only baseline (task B3): the model gets the data and writes the schedule itself, no tools.

This is the second of the three approaches compared in the report:
1. classic CSP (baselines/csp_backtracking.py): structured input, guaranteed rules;
2. LLM only (this file): the model reads the employees, availability and requirements as text
   and returns the whole week as JSON; nothing checks it while it is written;
3. the agent: LLM + 4 tools, CP-SAT inside.

The answer is judged by the same `check_schedule` as everything else: violations by rule,
coverage of the required positions, and, mid-week, whether days that already happened were
changed. One call = one request, so a run costs exactly one request of the daily quota.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from typing import Any

import openai

from tools.data import SHIFTS, week_dates
from tools.state import SchedulingState
from tools.validate import check_schedule, neighbour_rest_blocks

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
FIELDS = ("date", "shift", "skill", "employee_id")

PROMPT = """You are the shift scheduler of a warehouse. Write the schedule for the week {week}
(days {first} to {last}). You have no tools: use only the data below.

Rules (every one is mandatory)
1. Coverage: each (date, shift, skill) gets exactly the required number of employees, and each
   assigned employee has that skill.
2. An employee works at most one shift per day and at most max_shifts_per_week shifts this week.
3. Rest: nobody works a morning shift right after working the night shift of the day before.
{boundary}4. Availability: nobody is scheduled in a slot where they are unavailable.

Employees (employee_id, name, skills, max_shifts_per_week)
{employees}

Unavailable slots (every slot not listed here is available)
{unavailable}

Requirements (date, shift, skill, count)
{requirements}
{current}{note}
Answer with JSON only, no explanation, in exactly this form (one row per assigned employee):
{{"assignments": [["2027-01-03", "morning", "forklift", "E03"], ...]}}
"""


def build_prompt(state: SchedulingState, week_start: str, *, include_current: bool = False,
                 note: str | None = None) -> str:
    """The whole problem as text. Mid-week (state.today inside the week) the current schedule is
    always included, with the instruction to keep the days before today exactly as they are."""
    days = week_dates(week_start)
    today = state.today if state.today and days[0] < state.today <= days[-1] else None
    emp = state.dataset.employees
    employees = "\n".join(f"{e.employee_id}, {e.name}, {e.skills.replace(';', '+')}, "
                          f"{e.max_shifts_per_week}" for e in emp.itertuples())
    unavailable = "\n".join(
        f"{eid}: " + ", ".join(f"{d} {sh}" for d in days for sh in SHIFTS
                               if not state.is_available(eid, d, sh))
        for eid in emp.employee_id
        if any(not state.is_available(eid, d, sh) for d in days for sh in SHIFTS)) or "(none)"
    req = state.dataset.requirements
    requirements = "\n".join(f"{r.date}, {r.shift}, {r.skill}, {r.count}"
                             for r in req[req["date"].isin(days)].itertuples())
    night_before, morning_after = neighbour_rest_blocks(state, week_start)
    boundary = ""
    if night_before or morning_after:
        boundary = (f"   Week boundary: {', '.join(sorted(night_before)) or 'nobody'} worked the "
                    f"night before {days[0]} (no morning on {days[0]}); "
                    f"{', '.join(sorted(morning_after)) or 'nobody'} work the morning after "
                    f"{days[-1]} (no night on {days[-1]}).\n")
    current = ""
    if (include_current or today) and state.current.get(week_start):
        rows = "\n".join(", ".join(a[k] for k in FIELDS) for a in state.current[week_start])
        current = f"\nCurrent schedule (date, shift, skill, employee_id)\n{rows}\n"
        if today:
            current += (f"Today is {today}. Days before {today} already happened: copy their rows "
                        "exactly as they are. Change as few rows as possible from today on.\n")
    return PROMPT.format(week=week_start, first=days[0], last=days[-1], boundary=boundary,
                         employees=employees, unavailable=unavailable,
                         requirements=requirements, current=current,
                         note=f"\nManager's message: {note}\n" if note else "")


def parse_schedule(text: str | None) -> list[dict] | None:
    """The assignments in a model answer, or None when there is no usable JSON. Accepts rows as
    [date, shift, skill, employee_id] lists or as objects with those keys, inside a code fence
    or around other text."""
    if not text:
        return None
    text = _THINK.sub("", text)
    fenced = _FENCE.search(text)
    candidates = [fenced.group(1)] if fenced else []
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for chunk in candidates:
        try:
            data = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        rows = data.get("assignments") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            continue
        out = []
        for row in rows:
            if isinstance(row, list | tuple) and len(row) == 4:
                out.append(dict(zip(FIELDS, (str(x) for x in row), strict=True)))
            elif isinstance(row, dict) and all(k in row for k in FIELDS):
                out.append({k: str(row[k]) for k in FIELDS})
            else:
                return None
        return out
    return None


def coverage(state: SchedulingState, week_start: str, assignments: list[dict]) -> float:
    """Share of required positions filled by someone with the skill (extra people do not count)."""
    days = week_dates(week_start)
    req = state.dataset.requirements
    req = req[req["date"].isin(days)]
    have = Counter((a["date"], a["shift"], a["skill"]) for a in assignments
                   if (emp := state.employee(a["employee_id"])) and a["skill"] in emp["skills"])
    need = int(req["count"].sum())
    got = sum(min(have.get((r.date, r.shift, r.skill), 0), r.count) for r in req.itertuples())
    return round(got / need, 4) if need else 1.0


class _Timeout(Exception):
    pass


def _complete(client: Any, model: str, prompt: str, temperature: float, stream: bool,
              max_seconds: float) -> str | None:
    """The answer text. Streaming lets a run stop after max_seconds: reasoning models can think
    for minutes, and the provider's keep-alive bytes stop the HTTP timeout from ever firing."""
    kwargs = {"model": model, "messages": [{"role": "user", "content": prompt}],
              "temperature": temperature}
    if not stream:
        return client.chat.completions.create(**kwargs).choices[0].message.content
    t0, parts = time.perf_counter(), []
    for event in client.chat.completions.create(**kwargs, stream=True):
        if time.perf_counter() - t0 > max_seconds:
            raise _Timeout
        if event.choices and event.choices[0].delta.content:
            parts.append(event.choices[0].delta.content)
    return "".join(parts)


def solve_llm_only(client: Any, model: str, state: SchedulingState, week_start: str, *,
                   include_current: bool = False, note: str | None = None,
                   temperature: float = 0.0, stream: bool = False,
                   max_seconds: float = 900.0) -> dict:
    """Ask the model for the week's schedule (one request) and judge it. Never modifies `state`.

    status: "ok" (passes check_schedule and keeps the past), "invalid" (it does not),
    "parse_error" (no usable JSON), "timeout" (streaming only: no answer within max_seconds),
    "provider_error" (429, key, connection, API error).
    """
    if week_start not in state.dataset.weeks:
        return {"error": f"no data for week {week_start}. Known weeks: {state.dataset.weeks}"}
    prompt = build_prompt(state, week_start, include_current=include_current, note=note)
    out = {"week_start": week_start, "model": model, "requests": 1, "assignments": [],
           "violation_count": None, "violations_by_rule": {}, "coverage": None,
           "past_changed": None, "error_kind": None}
    t0 = time.perf_counter()
    try:
        text = _complete(client, model, prompt, temperature, stream, max_seconds)
    except _Timeout:
        return {**out, "status": "timeout", "seconds": round(time.perf_counter() - t0, 3)}
    except openai.RateLimitError:
        return {**out, "status": "provider_error", "error_kind": "rate_limit",
                "seconds": round(time.perf_counter() - t0, 3)}
    except openai.APIError as exc:
        return {**out, "status": "provider_error", "error_kind": type(exc).__name__,
                "seconds": round(time.perf_counter() - t0, 3)}
    out["seconds"] = round(time.perf_counter() - t0, 3)
    assignments = parse_schedule(text)
    if assignments is None:
        return {**out, "status": "parse_error", "raw": (text or "")[:500]}
    violations = check_schedule(state, week_start, assignments)
    days = week_dates(week_start)
    today = state.today if state.today and days[0] < state.today <= days[-1] else None
    key = lambda a: tuple(a[k] for k in FIELDS)  # noqa: E731
    past = 0
    if today:
        old = {key(a) for a in state.current.get(week_start, []) if a["date"] < today}
        new = {key(a) for a in assignments if a["date"] < today}
        past = len(old ^ new)
    out.update(assignments=assignments, violation_count=len(violations),
               violations_by_rule=dict(Counter(v["rule"] for v in violations)),
               coverage=coverage(state, week_start, assignments), past_changed=past,
               status="ok" if not violations and not past else "invalid")
    return out
