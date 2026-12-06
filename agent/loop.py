"""The agent loop: plan -> act (tool call) -> observe, until the model answers in text.

Works with any OpenAI-compatible chat-completions endpoint (Groq, OpenRouter, ...).
The client is injected, so tests can replace the model with a scripted fake.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import openai

from tools.registry import TOOL_SCHEMAS, call_tool
from tools.state import SchedulingState

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


@dataclass
class ToolStep:
    name: str
    arguments: dict | str
    result: dict


@dataclass
class AgentResult:
    answer: str | None
    steps: list[ToolStep] = field(default_factory=list)
    requests: int = 0  # M: model calls made for this user message
    error_kind: str | None = None  # rate_limit | auth | connection | model_error | max_steps
    error_message: str | None = None  # safe to show to the user (Hebrew)

    @property
    def ok(self) -> bool:
        return self.error_kind is None


ERROR_TEXT = {
    "rate_limit": "הגענו למגבלת הקצב של ספק המודל (שגיאה 429). נסו שוב בעוד דקה, "
                  "או בחרו מודל אחר בסרגל הצד.",
    "auth": "מפתח ה-API של הספק חסר או לא תקין. בדקו את ההגדרות (Secrets).",
    "connection": "אין חיבור לספק המודל כרגע. נסו שוב בעוד רגע.",
    "model_error": "המודל החזיר שגיאה ולא הצליח להשלים את הבקשה. נסו לנסח מחדש או לבחור מודל אחר.",
    "max_steps": "הסוכן לא הגיע לתשובה בתוך מספר הצעדים המותר. נסו לפצל את הבקשה.",
}


def _parse_args(raw: str | None) -> dict | str:
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError:
        return raw or ""


def run_agent(client: Any, model: str, state: SchedulingState, system_prompt: str,
              history: list[dict], user_message: str, *, max_steps: int = 8,
              temperature: float = 0.0,
              on_step: Callable[[ToolStep], None] | None = None) -> tuple[AgentResult, list[dict]]:
    """Answer one user message. Returns the result and the updated chat history.

    `history` holds only user/assistant text turns (no tool traffic), which keeps every
    request small; the tools re-read the current state when needed.
    `on_step` is called after each tool call, so a UI can show steps while the agent runs.
    """
    messages: list[dict] = [{"role": "system", "content": system_prompt}, *history,
                            {"role": "user", "content": user_message}]
    result = AgentResult(answer=None)

    for _ in range(max_steps):
        try:
            result.requests += 1
            resp = client.chat.completions.create(
                model=model, messages=messages, tools=TOOL_SCHEMAS, tool_choice="auto",
                temperature=temperature,
            )
        except openai.RateLimitError:
            return _fail(result, "rate_limit"), history
        except openai.AuthenticationError:
            return _fail(result, "auth"), history
        except openai.APIConnectionError:
            return _fail(result, "connection"), history
        except openai.APIError as exc:
            return _fail(result, "model_error", detail=str(exc)), history

        msg = resp.choices[0].message
        calls = msg.tool_calls or []
        if not calls:
            result.answer = _THINK.sub("", msg.content or "").strip()
            new_history = [*history, {"role": "user", "content": user_message},
                           {"role": "assistant", "content": result.answer}]
            return result, new_history

        messages.append({
            "role": "assistant", "content": msg.content or "",
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": c.function.name,
                                         "arguments": c.function.arguments or "{}"}}
                           for c in calls],
        })
        for c in calls:
            out = call_tool(state, c.function.name, c.function.arguments or "{}")
            step = ToolStep(c.function.name, _parse_args(c.function.arguments), out)
            result.steps.append(step)
            if on_step:
                on_step(step)
            messages.append({"role": "tool", "tool_call_id": c.id,
                             "content": json.dumps(out, ensure_ascii=False)})

    return _fail(result, "max_steps"), history


def _fail(result: AgentResult, kind: str, detail: str | None = None) -> AgentResult:
    result.error_kind = kind
    result.error_message = ERROR_TEXT[kind]
    if detail:
        result.error_message += f" ({detail[:200]})"
    return result
