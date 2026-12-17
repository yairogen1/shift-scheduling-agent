"""is_correct for the evaluation: grades what the agent DID, not how it phrased it.

A question's "checks" look at three things after the conversation ends:
- the tool calls the agent made (name + key arguments),
- the session state (availability overrides, the week's current schedule, its validity),
- facts in the final answer (employee names, or text that must NOT appear).

A question may set "today" (ISO date, default config.toml's today): the conversation happens
on that day, so days before it are history. "past_unchanged" checks they are exactly the
published schedule; "valid_from_today" checks the rules from today on (a past day may now
break a rule after the fact, e.g. someone reported sick for yesterday, and is not re-judged).

Every check is deterministic code. A question is correct only when all its checks pass;
`grade` also returns which checks failed, which feeds the failure classification.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from tools.data import SHIFTS
from tools.state import SchedulingState
from tools.validate import check_schedule

QUESTIONS_PATH = Path(__file__).resolve().parent / "questions.jsonl"
WRITE_TOOLS = ("update_availability", "solve_schedule")


@dataclass
class Step:
    """One tool call: same shape as agent.loop.ToolStep, so the runner can pass those."""
    name: str
    arguments: dict | str
    result: dict


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _args_match(step: Step, want: dict) -> bool:
    args = step.arguments if isinstance(step.arguments, dict) else {}
    return all(args.get(k) == v for k, v in want.items())


def _called(steps: list[Step], spec: dict) -> bool:
    return any(s.name == spec["tool"] and _args_match(s, spec.get("args", {})) for s in steps)


def _expand(eid: str, day: str, shift: str, available: bool):
    for s in SHIFTS if shift == "all" else [shift]:
        yield (eid, day, s), available


def _slot_assigned(state: SchedulingState, eid: str, day: str, shift: str) -> bool:
    return any(a["employee_id"] == eid and a["date"] == day and a["shift"] == shift
               for weeks in state.current.values() for a in weeks)


def _key(a: dict) -> tuple:
    return a["date"], a["shift"], a["skill"], a["employee_id"]


def grade(question: dict, state: SchedulingState, steps: list[Step],
          answer: str | None) -> tuple[bool, list[str]]:
    """Return (correct, failed check names). `state` is the session state after the run."""
    c = question["checks"]
    text = answer or ""
    failed: list[str] = []

    def check(name: str, ok: bool) -> None:
        if not ok:
            failed.append(name)

    if not text.strip():
        failed.append("empty_answer")

    # --- tool calls ------------------------------------------------------------------
    for spec in c.get("called", []):
        check(f"called:{spec['tool']}", _called(steps, spec))
    if "called_any" in c:
        check("called_any", any(_called(steps, spec) for spec in c["called_any"]))
    for tool in c.get("not_called", []):
        check(f"not_called:{tool}", not any(s.name == tool for s in steps))
    if "solve_status" in c:
        check(f"solve_status:{c['solve_status']}",
              any(s.name == "solve_schedule" and s.result.get("status") == c["solve_status"]
                  for s in steps))

    # --- session state ---------------------------------------------------------------
    for eid, day, shift, available in c.get("overrides", []):
        for key, val in _expand(eid, day, shift, available):
            check(f"override:{'/'.join(key)}", state.overrides.get(key) is val)
    if c.get("no_overrides"):
        check("no_overrides", not state.overrides)
    for eid in c.get("no_override_for", []):
        check(f"no_override_for:{eid}", not any(k[0] == eid for k in state.overrides))
    if "valid_week" in c:
        week = c["valid_week"]
        cur = state.current.get(week)
        check(f"valid_week:{week}", bool(cur) and check_schedule(state, week, cur) == [])
    if "valid_from_today" in c:
        week, today = c["valid_from_today"], question["today"]
        cur = state.current.get(week)
        live = [v for v in check_schedule(state, week, cur or [])
                if v.get("date") is None or v["date"] >= today]
        check(f"valid_from_today:{week}", bool(cur) and not live)
    if c.get("past_unchanged"):
        today = question["today"]
        base = SchedulingState.fresh(state.dataset).current
        past = lambda weeks: sorted(_key(a) for w in weeks.values() for a in w  # noqa: E731
                                    if a["date"] < today)
        check("past_unchanged", past(state.current) == past(base))
    if "unchanged_week" in c:
        week = c["unchanged_week"]
        base = SchedulingState.fresh(state.dataset).current.get(week, [])
        check(f"unchanged_week:{week}",
              sorted(map(_key, state.current.get(week, []))) == sorted(map(_key, base)))
    for eid, day, shift in c.get("assigned", []):
        check(f"assigned:{eid}/{day}/{shift}", _slot_assigned(state, eid, day, shift))
    for eid, day, shift in c.get("not_assigned", []):
        check(f"not_assigned:{eid}/{day}/{shift}", not _slot_assigned(state, eid, day, shift))

    # --- facts in the answer (names and fixed strings, never phrasing) -----------------
    for group in c.get("answer_all", []):
        check(f"answer_has:{group[0]}", any(alt in text for alt in group))
    for pattern in c.get("answer_regex", []):
        check(f"answer_regex:{pattern}", re.search(pattern, text) is not None)
    for bad in c.get("answer_none", []):
        check(f"answer_none:{bad}", bad not in text)
    if c.get("answer_no_employee_names"):
        names = [n for n in state.dataset.employees["name"] if n in text]
        check("answer_no_employee_names", not names)

    return not failed, failed
