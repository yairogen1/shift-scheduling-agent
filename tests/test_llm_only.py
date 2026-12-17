"""LLM-only baseline (tests/CASES.md L1-L10). No network: the model is a scripted fake.

Red stage: EMPTY_IMPL=baselines.llm_only:build_prompt,baselines.llm_only:parse_schedule,\
baselines.llm_only:solve_llm_only pytest tests/test_llm_only.py
"""

import json

import httpx2 as httpx
import openai
import pytest

from baselines.llm_only import build_prompt, parse_schedule, solve_llm_only
from tests.test_agent_loop import FakeClient, _completion
from tools.state import SchedulingState

WEEK, NEXT_WEEK = "2027-01-03", "2027-01-10"
WED = "2027-01-06"
FIELDS = ("date", "shift", "skill", "employee_id")


@pytest.fixture
def state():
    return SchedulingState.fresh()


def answer(rows, as_lists=True):
    data = [[a[k] for k in FIELDS] for a in rows] if as_lists else rows
    return json.dumps({"assignments": data}, ensure_ascii=False)


def ask(state, text, **kw):
    client = FakeClient([_completion(content=text)])
    return client, solve_llm_only(client, "fake", state, WEEK, **kw)


def test_l1_prompt_has_the_whole_problem(state):
    p = build_prompt(state, WEEK)
    assert all(f"E{i:02d}," in p for i in range(1, 23))
    assert p.count("\n2027-01-") >= 40  # every requirement row of the week
    assert "max_shifts_per_week" in p and "Rest" in p and "Unavailable" in p
    assert "Current schedule" not in p  # from scratch unless asked
    assert "Current schedule" in build_prompt(state, WEEK, include_current=True)
    assert "Manager's message: דנה חולה" in build_prompt(state, WEEK, note="דנה חולה")


def test_l2_mid_week_prompt_keeps_the_past(state):
    state.today = WED
    p = build_prompt(state, WEEK)
    assert "Current schedule" in p and f"Days before {WED} already happened" in p


def test_l3_parse_accepts_the_usual_answer_shapes(state):
    rows = state.current[WEEK][:3]
    assert parse_schedule(answer(rows)) == rows
    assert parse_schedule(answer(rows, as_lists=False)) == rows
    assert parse_schedule("<think>hmm {x}</think>```json\n" + answer(rows) + "\n```") == rows
    assert parse_schedule("Here it is: " + answer(rows) + " Good luck!") == rows


@pytest.mark.parametrize("text", [None, "", "no json here", '{"assignments": "none"}',
                                  '{"assignments": [["2027-01-03", "morning"]]}', "[1, 2]"])
def test_l4_parse_rejects_unusable_answers(text):
    assert parse_schedule(text) is None


def test_l5_valid_schedule_is_ok(state):
    client, r = ask(state, answer(state.current[WEEK]))
    assert r["status"] == "ok" and r["violation_count"] == 0 and r["coverage"] == 1.0
    assert r["requests"] == 1 and len(client.requests) == 1
    assert "tools" not in client.requests[0]  # LLM only: no tools offered


def test_l6_violations_are_counted_by_rule(state):
    rows = [dict(a) for a in state.current[WEEK]]
    dropped = rows.pop(0)
    unavailable = next((e, d, s) for (e, d, s), ok in state._base_availability.items()
                       if not ok and d == rows[0]["date"] and s == rows[0]["shift"])
    rows[0] = {**rows[0], "employee_id": unavailable[0]}
    rows.append({**rows[1], "employee_id": "E99"})  # an employee that does not exist
    _, r = ask(state, answer(rows))
    assert r["status"] == "invalid"
    by_rule = r["violations_by_rule"]
    assert by_rule["coverage"] >= 1 and by_rule["unknown_employee"] == 1
    assert by_rule.get("availability", 0) + by_rule.get("skill", 0) >= 1
    assert r["coverage"] < 1.0 and dropped not in r["assignments"]


def test_l7_no_json_is_a_parse_error(state):
    _, r = ask(state, "I cannot build this schedule.")
    assert r["status"] == "parse_error" and r["violation_count"] is None
    assert r["raw"].startswith("I cannot")


def test_l8_rate_limit_is_a_provider_error(state):
    err = openai.RateLimitError("429", response=httpx.Response(
        429, request=httpx.Request("POST", "http://x")), body=None)
    r = solve_llm_only(FakeClient([err]), "fake", state, WEEK)
    assert r["status"] == "provider_error" and r["error_kind"] == "rate_limit"


def test_l9_changing_a_past_day_is_invalid(state):
    state.today = WED
    rows = [a for a in state.current[WEEK] if a != state.current[WEEK][0]]  # drops a Sunday row
    _, r = ask(state, answer(rows))
    assert r["past_changed"] == 1 and r["status"] == "invalid"


def test_l10_state_untouched_and_unknown_week(state):
    before = [dict(a) for a in state.current[WEEK]]
    ask(state, answer(state.current[WEEK][:5]))
    assert state.current[WEEK] == before and NEXT_WEEK not in state.current
    r = solve_llm_only(FakeClient([]), "fake", state, "2030-01-06")
    assert "no data for week" in r["error"]


def test_l11_results_table(state):
    from scripts.llm_only_run import to_markdown

    _, ok = ask(state, answer(state.current[WEEK]))
    _, bad = ask(state, "no json")
    limited = {**ok, "status": "provider_error"}
    rows = [{**r, "label": "M"} for r in (ok, bad, limited)]
    md = to_markdown(rows)
    assert f"| M | {WEEK} | 2 | 1/2 |" in md  # the 429 is not counted
    assert "| 1 | 100.0% | 0.0 | none | 0 |" in md


class _Chunk:
    def __init__(self, text):
        delta = type("Delta", (), {"content": text})()
        self.choices = [type("Choice", (), {"delta": delta})()]


def test_l12_streamed_answer_and_time_cap(state):
    text = answer(state.current[WEEK])
    chunks = [_Chunk(None)] + [_Chunk(text[i:i + 50]) for i in range(0, len(text), 50)]
    client = FakeClient([iter(chunks)])
    r = solve_llm_only(client, "fake", state, WEEK, stream=True)
    assert r["status"] == "ok" and client.requests[0]["stream"] is True
    r = solve_llm_only(FakeClient([iter(chunks)]), "fake", state, WEEK, stream=True,
                       max_seconds=-1)
    assert r["status"] == "timeout" and r["violation_count"] is None
