"""Week simulation and Monte Carlo (tests/CASES.md W1-W12). No network: the agent is a fake.

Red stage: EMPTY_IMPL=sim.run_week:handle_event,sim.run_week:summarize pytest tests/test_run_week.py
"""

import json

import openai
import pytest

from sim.events import sample_day_events
from sim.run_week import (
    AgentSetup,
    handle_event,
    live_violations,
    monte_carlo,
    simulate_week,
    summarize,
    to_markdown,
)
from tests.test_agent_loop import FakeClient, _completion
from tools.state import SchedulingState

WEEK = "2027-01-03"
FRIDAY = "2027-01-08"
ALL_ABSENT = {"absence": 1.0, "sick": 0.0, "return": 0.0}


@pytest.fixture
def state():
    return SchedulingState.fresh()


def absence_on(state, day):
    """A real event drawn for `day` with absence rate 1 (one scheduled worker misses a shift)."""
    import random

    state.today = day
    return sample_day_events(state, WEEK, day, random.Random(0), ALL_ABSENT)[0]


def dana_sick_from_friday(state):
    state.today = FRIDAY
    return {"type": "sick", "employee_id": "E01", "date": FRIDAY,
            "message_he": "דנה כהן חולה מיום שישי, 2027-01-08, ועד סוף השבוע."}


def test_w1_same_seed_same_week():
    a = simulate_week(WEEK, 1, "cpsat")
    b = simulate_week(WEEK, 1, "cpsat")
    strip = lambda w: [{k: v for k, v in e.items() if k != "seconds"} for e in w["events"]]  # noqa: E731
    assert strip(a) == strip(b) and a["events"]


def test_w2_cpsat_repairs_with_the_minimum_number_of_changes():
    for w in monte_carlo("cpsat", list(range(6))):
        for e in w["events"]:
            assert e["outcome"] in ("repaired", "reported_infeasible")
            if e["outcome"] == "repaired":
                assert e["valid"] and e["changes"] == e["truth_changes"]


@pytest.mark.parametrize("method", ["cpsat", "backtracking"])
def test_w3_days_before_today_never_change(method):
    weeks = monte_carlo(method, list(range(4)), rates=ALL_ABSENT)
    events = [e for w in weeks for e in w["events"]]
    assert len(events) >= 20  # one absence a day, every day
    assert all(e["past_changed"] == 0 for e in events)


def test_w4_backtracking_is_valid_but_changes_more_than_cpsat():
    weeks = monte_carlo("backtracking", list(range(4)), rates=ALL_ABSENT)
    repaired = [e for w in weeks for e in w["events"] if e["outcome"] == "repaired"]
    assert repaired and all(e["valid"] for e in repaired)
    assert all(e["changes"] >= e["truth_changes"] for e in repaired)
    assert sum(e["changes"] for e in repaired) > sum(e["truth_changes"] for e in repaired)


@pytest.mark.parametrize("method", ["cpsat", "backtracking"])
def test_w5_no_valid_schedule_is_reported_and_the_shortage_accepted(state, method):
    nxt, rec = handle_event(state, WEEK, dana_sick_from_friday(state), method)
    assert rec["feasible"] is False and rec["outcome"] == "reported_infeasible"
    assert any(u["date"] == FRIDAY and u["skill"] == "forklift" for u in rec["uncovered"])
    # the week goes on from a valid schedule with the shortage accepted
    nxt.today = FRIDAY
    assert live_violations(nxt, WEEK) == []
    assert not any(a["employee_id"] == "E01" and a["date"] >= FRIDAY for a in nxt.current[WEEK])


def test_w6_handle_event_does_not_modify_the_given_state(state):
    before = [dict(a) for a in state.current[WEEK]]
    handle_event(state, WEEK, absence_on(state, "2027-01-05"), "backtracking")
    assert state.current[WEEK] == before and state.overrides == {}


def test_w7_agent_that_uses_its_tools_repairs_the_event(state):
    event = absence_on(state, "2027-01-05")
    client = FakeClient([
        _completion(tool_calls=[("update_availability",
                                 {"employee": event["employee_id"], "date": event["date"],
                                  "shift": event["shift"], "available": False})]),
        _completion(tool_calls=[("solve_schedule", {"week_start": WEEK})]),
        _completion(content="עדכנתי ותיקנתי את הסידור."),
    ])
    _, rec = handle_event(state, WEEK, event, "agent", agent=AgentSetup(client, "fake"))
    assert rec["outcome"] == "repaired" and rec["requests"] == 3
    assert rec["tools"] == ["update_availability", "solve_schedule"]
    assert rec["tool_calls"][0]["arguments"]["date"] == event["date"]  # kept for diagnosis
    assert rec["tool_calls"][1]["status"] == "ok"
    first_user = next(m for m in client.requests[0]["messages"] if m["role"] == "user")
    assert first_user["content"].startswith(event["message_he"])


def test_w8_agent_that_only_talks_fails_and_the_week_goes_on_from_the_truth(state):
    event = absence_on(state, "2027-01-05")
    client = FakeClient([_completion(content="בסדר, טופל.")])
    nxt, rec = handle_event(state, WEEK, event, "agent", agent=AgentSetup(client, "fake"))
    assert rec["outcome"] == "failed" and rec["valid"] is False and rec["status"] == "no_solve"
    nxt.today = event["date"]
    assert live_violations(nxt, WEEK) == []


def test_w9_agent_reporting_no_solution_is_correct_when_there_is_none(state):
    client = FakeClient([
        _completion(tool_calls=[("update_availability",
                                 {"employee": "E01", "date": FRIDAY, "available": False})]),
        _completion(tool_calls=[("solve_schedule", {"week_start": WEEK})]),
        _completion(content="אין סידור חוקי: חסר מלגזן ביום שישי."),
    ])
    _, rec = handle_event(state, WEEK, dana_sick_from_friday(state), "agent",
                          agent=AgentSetup(client, "fake"))
    assert rec["feasible"] is False and rec["outcome"] == "reported_infeasible"


def test_w10_rate_limit_is_a_provider_error_and_stops_the_week():
    import httpx2 as httpx

    err = openai.RateLimitError("429", response=httpx.Response(
        429, request=httpx.Request("POST", "http://x")), body=None)
    week = simulate_week(WEEK, 0, "agent", rates=ALL_ABSENT,
                         agent=AgentSetup(FakeClient([err]), "fake"))
    assert week["provider_error"] and week["event_count"] == 1
    assert summarize([week])["weeks"] == 0 and summarize([week])["provider_error_weeks"] == 1


def test_w11_summary_and_markdown():
    zero = simulate_week(WEEK, 0, "cpsat", rates={"absence": 0, "sick": 0, "return": 0})
    assert zero["events"] == [] and zero["success"]
    weeks = monte_carlo("cpsat", [0, 1, 2], rates=ALL_ABSENT)
    s = summarize(weeks)
    assert s["weeks"] == 3 and s["events"] == sum(w["event_count"] for w in weeks) >= 21
    assert s["events_correct"] == s["events"] and s["weeks_success"] == 3
    lo, hi = s["weeks_ci"]
    assert 0 < lo < 1 and hi == 1.0
    md = to_markdown({"cpsat": s})
    assert "| cpsat | 3 | 3/3 |" in md


def test_w12_invalid_input(state):
    with pytest.raises(ValueError, match="unknown method"):
        simulate_week(WEEK, 0, "magic")
    with pytest.raises(ValueError, match="no data for week"):
        simulate_week("2030-01-06", 0, "cpsat")
    with pytest.raises(ValueError, match="needs an AgentSetup"):
        handle_event(state, WEEK, absence_on(state, "2027-01-05"), "agent")


def test_w13_script_resumes_and_writes_the_table(tmp_path):
    from scripts.monte_carlo import load_runs, run, write_table

    run("cpsat", [0, 1], None, runs_dir=tmp_path)
    run("cpsat", [0, 1, 2], None, runs_dir=tmp_path)  # 0 and 1 are skipped
    runs = load_runs(tmp_path)
    assert [w["seed"] for w in runs["cpsat"]] == [0, 1, 2]
    text = write_table(runs, tmp_path / "table.md")
    assert "| cpsat | 3 | 3/3 |" in text and "already happened, all methods: 0." in text
    stale = {**runs["cpsat"][0], "provider_error": True}
    with (tmp_path / "cpsat.jsonl").open("a", encoding="utf-8") as f:  # an old 429, then a rerun
        f.write(json.dumps(stale) + "\n" + json.dumps(runs["cpsat"][0]) + "\n")
    assert [w["seed"] for w in load_runs(tmp_path)["cpsat"]] == [0, 1, 2]
