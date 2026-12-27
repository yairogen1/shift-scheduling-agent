"""Chat with the agent in the terminal.

    python -m agent.cli                      # default model from config.toml
    python -m agent.cli --model qwen/qwen3-32b
"""

from __future__ import annotations

import argparse
import json

from agent.config import MissingKeyError, load_config, make_client
from agent.loop import run_agent
from agent.prompt import build_system_prompt
from tools.state import SchedulingState


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", help="label or model id from config.toml")
    args = parser.parse_args()

    cfg = load_config()
    choice = cfg.model(args.model)
    try:
        client = make_client(choice)
    except MissingKeyError as exc:
        raise SystemExit(str(exc)) from None
    state = SchedulingState.resume()  # from the latest approved schedule, if any
    state.today = cfg.today  # what already happened is kept as it is
    state.now_shift = cfg.now_shift
    prompt = build_system_prompt(cfg.today, state.dataset.weeks, cfg.now_shift)
    history: list[dict] = []
    print(f"model: {choice.label}. Empty line to quit.")
    while (text := input("\n> ").strip()):
        result, history = run_agent(client, choice.model, state, prompt, history, text,
                                    max_steps=cfg.max_steps, temperature=cfg.temperature)
        for s in result.steps:
            print(f"  [tool] {s.name}({json.dumps(s.arguments, ensure_ascii=False)})"
                  f" -> {json.dumps(s.result, ensure_ascii=False)[:160]}")
        print(result.answer if result.ok else f"!! {result.error_message}")
        print(f"  (requests: {result.requests})")


if __name__ == "__main__":
    main()
