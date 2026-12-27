"""Agent-loop tests with a scripted fake model (no network, no API key)."""

import json

import httpx2 as httpx
import openai
import pytest
from openai.types.chat import ChatCompletion

from agent.config import load_config
from agent.loop import run_agent
from agent.prompt import build_system_prompt
from tools.state import SchedulingState


def _completion(content=None, tool_calls=None):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = [
            {"id": f"call_{i}", "type": "function",
             "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}
            for i, (name, args) in enumerate(tool_calls)
        ]
    return ChatCompletion.model_validate({
        "id": "x", "object": "chat.completion", "created": 0, "model": "fake",
        "choices": [{"index": 0, "finish_reason": "stop", "message": msg}],
    })


class FakeClient:
    """Returns the scripted replies in order and records every request."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.requests.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def state():
    return SchedulingState.fresh()


def _run(client, state, text="שאלה", history=None):
    prompt = build_system_prompt("2027-01-03", state.dataset.weeks)
    return run_agent(client, "fake", state, prompt, history or [], text, max_steps=4)


def test_tool_then_answer(state):
    client = FakeClient([
        _completion(tool_calls=[("update_availability",
                                 {"employee": "E01", "date": "2027-01-05", "available": False})]),
        _completion(tool_calls=[("solve_schedule", {"week_start": "2027-01-03"}),
                                ("validate_schedule", {"week_start": "2027-01-03"})]),
        _completion("<think>plan</think>עודכן. הסידור תקין."),
    ])
    result, history = _run(client, state, "דנה לא זמינה בשלישי")
    assert result.ok and result.answer == "עודכן. הסידור תקין."
    assert [s.name for s in result.steps] == [
        "update_availability", "solve_schedule", "validate_schedule"]
    assert result.steps[2].result["valid"] is True
    assert result.requests == 3
    # the tool output reached the model as a tool message
    last = client.requests[-1]["messages"]
    assert last[-1]["role"] == "tool" and '"valid": true' in last[-1]["content"]
    # history keeps only text turns
    assert [m["role"] for m in history] == ["user", "assistant"]


def test_tool_error_goes_back_to_model(state):
    client = FakeClient([
        _completion(tool_calls=[("update_availability",
                                 {"employee": "יוסי", "date": "2027-01-05", "available": False})]),
        _completion("לאיזה יוסי הכוונה?"),
    ])
    result, _ = _run(client, state)
    assert result.steps[0].result["error"] == "ambiguous_name"
    assert result.answer == "לאיזה יוסי הכוונה?"


def test_rate_limit_is_reported_not_raised(state):
    req = httpx.Request("POST", "https://example.test")
    err = openai.RateLimitError("slow down", response=httpx.Response(429, request=req), body=None)
    result, history = _run(FakeClient([err]), state)
    assert result.error_kind == "rate_limit" and "429" in result.error_message
    assert history == []


def test_max_steps(state):
    loop = [_completion(tool_calls=[("validate_schedule", {"week_start": "2027-01-03"})])] * 4
    result, _ = _run(FakeClient(loop), state)
    assert result.error_kind == "max_steps" and result.requests == 4


def test_system_prompt_has_dates_and_rules():
    cfg = load_config()
    prompt = build_system_prompt(cfg.today, ["2027-01-03", "2027-01-10"])
    assert "next week\" starts 2027-01-10" in prompt
    assert "שלישי=2027-01-05" in prompt
    assert len(cfg.models) >= 2


def test_on_step_reports_each_tool_call_as_it_runs(state):
    client = FakeClient([
        _completion(tool_calls=[("get_week", {"week_start": "2027-01-03"})]),
        _completion("תשובה"),
    ])
    seen = []
    prompt = build_system_prompt("2027-01-03", state.dataset.weeks)
    result, _ = run_agent(client, "fake", state, prompt, [], "שאלה", max_steps=4,
                          on_step=seen.append)
    assert result.ok and [s.name for s in seen] == ["get_week"]


@pytest.mark.parametrize("body, kind", [
    ("Provider returned error", "provider"),  # seen 2026-12-20 (400) and 2026-12-24 (404)
    ("tool call validation failed", "model_error"),  # the model's own fault stays graded
])
def test_provider_outage_is_not_the_models_fault(state, body, kind):
    response = httpx.Response(404, request=httpx.Request("POST", "http://x"))
    error = openai.NotFoundError(f"Error code: 404 - {body}", response=response, body=None)
    result, _ = _run(FakeClient([error]), state)
    assert result.answer is None and result.error_kind == kind


def test_overloaded_server_is_not_the_models_fault(state):
    response = httpx.Response(503, request=httpx.Request("POST", "http://x"))
    error = openai.InternalServerError("Error code: 503", response=response, body=None)
    result, _ = _run(FakeClient([error]), state)
    assert result.answer is None and result.error_kind == "provider"


def test_gemini_signature_goes_back_with_the_tool_call(state):
    signed = _completion(tool_calls=[("get_week", {"week_start": "2027-01-03"})])
    extra = {"google": {"thought_signature": "abc"}}
    data = signed.model_dump()
    data["choices"][0]["message"]["tool_calls"][0]["extra_content"] = extra
    plain = _completion(tool_calls=[("get_week", {"week_start": "2027-01-03"})])
    client = FakeClient([ChatCompletion.model_validate(data), plain, _completion("תשובה")])
    result, _ = _run(client, state)
    assert result.ok
    first, second = [m["tool_calls"][0] for m in client.requests[-1]["messages"]
                     if m.get("tool_calls")]
    assert first["extra_content"] == extra
    assert "extra_content" not in second  # other providers get exactly what they got before
