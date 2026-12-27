"""First tool-calling check for every model in config.toml (the c/R for the registration form).

    python scripts/smoke_tool_calling.py                  # every model
    python scripts/smoke_tool_calling.py "GLM 5.3 (OpenRouter free)"

For each probe, a run counts as correct when the model's FIRST action is the expected tool
with the expected key argument. Models whose API key is missing are skipped.
This is a quick screen, not the evaluation (that one lives in eval/ with 30+ questions).
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import openai  # noqa: E402

from agent.config import get_api_key, load_config, make_client  # noqa: E402
from agent.prompt import build_system_prompt  # noqa: E402
from tools.registry import TOOL_SCHEMAS  # noqa: E402
from tools.state import SchedulingState  # noqa: E402

# (user message, expected tool, (argument, expected value) or None)
PROBES = [
    ("מי עובד בלילה ביום חמישי השבוע?", "get_week", ("week_start", "2027-01-03")),
    ("דנה כהן לא זמינה ביום שלישי הבא", "update_availability", ("date", "2027-01-12")),
    ("תבנה את הסידור לשבוע הבא", "solve_schedule", ("week_start", "2027-01-10")),
    ("תבדוק שהסידור של השבוע תקין", "validate_schedule", ("week_start", "2027-01-03")),
    ("יוסי לוי לא יכול לעבוד ביום ראשון בבוקר השבוע", "update_availability",
     ("date", "2027-01-03")),
]


def probe(client, model: str, prompt: str, text: str, tool: str, arg) -> tuple[bool, str]:
    resp = client.chat.completions.create(
        model=model, temperature=0, tools=TOOL_SCHEMAS, tool_choice="auto",
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": text}])
    calls = resp.choices[0].message.tool_calls or []
    if not calls:
        return False, "no tool call"
    first = calls[0].function
    if first.name != tool:
        return False, f"called {first.name}"
    try:
        args = json.loads(first.arguments or "{}")
    except json.JSONDecodeError:
        return False, "invalid JSON arguments"
    if arg and args.get(arg[0]) != arg[1]:
        return False, f"{arg[0]}={args.get(arg[0])!r}"
    return True, "ok"


def main() -> None:
    cfg = load_config()
    state = SchedulingState.fresh()
    prompt = build_system_prompt(cfg.today, state.dataset.weeks)
    print(f"tool-calling smoke test, {date.today().isoformat()}, {len(PROBES)} probes per model\n")
    wanted = sys.argv[1:]
    for choice in [cfg.model(w) for w in wanted] if wanted else cfg.models:
        if not get_api_key(choice):
            print(f"- {choice.label}: skipped ({choice.api_key_env} not set)")
            continue
        client = make_client(choice)
        ok, notes = 0, []
        for text, tool, arg in PROBES:
            try:
                good, note = probe(client, choice.model, prompt, text, tool, arg)
            except openai.RateLimitError:
                good, note = False, "429 rate limit"
            except openai.APIError as exc:
                good, note = False, f"API error: {str(exc)[:80]}"
            ok += good
            if not good:
                notes.append(f"'{text[:25]}…': {note}")
        print(f"- {choice.label}: {ok}/{len(PROBES)}")
        for n in notes:
            print(f"    {n}")


if __name__ == "__main__":
    main()
