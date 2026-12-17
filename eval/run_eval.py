"""Run the evaluation questions against real models and save one JSON line per run.

    python -m eval.run_eval --model "Nemotron 3 Ultra (OpenRouter free)" --runs 1
    python -m eval.run_eval --model nvidia/nemotron-3.5-super-vl:free --ids L01 A03

Every question starts from a fresh session state; multi-turn questions are sent turn by turn
with the chat history, exactly like the app does. Results are appended to
eval/results/<model-slug>.jsonl and the script resumes: a (question, run) pair that already
has a graded line is skipped, so a run interrupted by the provider's daily quota can simply
be started again the next day.

Provider errors (429, connection, ...) are recorded with `error_kind` and are NOT graded:
they say nothing about the model's ability and are reported separately.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from agent.config import AppConfig, ModelChoice, load_config, make_client
from agent.loop import run_agent
from agent.prompt import build_system_prompt
from eval.grading import Step, grade, load_questions
from tools.state import SchedulingState

RESULTS_DIR = Path(__file__).resolve().parent / "results"
PROVIDER_ERRORS = {"rate_limit", "auth", "connection"}


def slug(model_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9.]+", "-", model_id).strip("-")


def done_keys(path: Path) -> set[tuple[str, int]]:
    """(question id, run) pairs that already have a graded result (provider errors are retried)."""
    if not path.exists():
        return set()
    keys = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r.get("error_kind") not in PROVIDER_ERRORS:
                keys.add((r["id"], r["run"]))
    return keys


def run_question(client, choice: ModelChoice, cfg: AppConfig, question: dict) -> dict:
    """One full conversation for one question. Returns the record to save (not yet graded)."""
    today = question.get("today", cfg.today)  # disruption questions happen mid-week
    state = SchedulingState.fresh()
    state.today = today
    prompt = build_system_prompt(today, state.dataset.weeks)
    history: list[dict] = []
    steps: list[Step] = []
    answers: list[str | None] = []
    requests, error_kind, error_message = 0, None, None
    started = time.monotonic()
    for turn in question["turns"]:
        result, history = run_agent(client, choice.model, state, prompt, history, turn,
                                    max_steps=cfg.max_steps, temperature=cfg.temperature)
        requests += result.requests
        steps += [Step(s.name, s.arguments, s.result) for s in result.steps]
        answers.append(result.answer)
        if not result.ok:
            error_kind, error_message = result.error_kind, result.error_message
            break
    return {"state": state, "steps": steps, "answers": answers, "requests": requests,
            "error_kind": error_kind, "error_message": error_message,
            "prompt_sha": hashlib.sha1(prompt.encode()).hexdigest()[:10],
            "seconds": round(time.monotonic() - started, 1)}


def to_record(question: dict, run: int, choice: ModelChoice, raw: dict) -> dict:
    rec = {
        "id": question["id"], "category": question["category"], "run": run,
        "model": choice.model, "label": choice.label, "prompt_sha": raw["prompt_sha"],
        "time": datetime.now().isoformat(timespec="seconds"),
        "requests": raw["requests"], "seconds": raw["seconds"],
        "error_kind": raw["error_kind"], "error_message": raw["error_message"],
        "tool_calls": [{"name": s.name, "arguments": s.arguments,
                        "result_error": s.result.get("error"),
                        "status": s.result.get("status")} for s in raw["steps"]],
        "answers": raw["answers"],
    }
    if raw["error_kind"] in PROVIDER_ERRORS:
        rec["correct"], rec["failed"] = None, ["provider_error"]
    else:
        # max_steps / model_error are the agent's failure: grade them (they will fail).
        rec["correct"], rec["failed"] = grade(question, raw["state"], raw["steps"],
                                              raw["answers"][-1] if raw["answers"] else None)
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True, help="label or model id from config.toml")
    ap.add_argument("--runs", type=int, default=1, help="repetitions of every question")
    ap.add_argument("--ids", nargs="*", help="only these question ids")
    ap.add_argument("--sleep", type=float, default=4.0, help="seconds between questions")
    ap.add_argument("--max-rate-limits", type=int, default=2,
                    help="stop after this many consecutive 429s (daily quota reached)")
    args = ap.parse_args(argv)

    cfg = load_config()
    choice = cfg.model(args.model)
    client = make_client(choice)
    questions = [q for q in load_questions() if not args.ids or q["id"] in args.ids]
    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{slug(choice.model)}.jsonl"
    done = done_keys(out)

    todo = [(q, r) for r in range(1, args.runs + 1) for q in questions if (q["id"], r) not in done]
    print(f"{choice.label}: {len(todo)} to run, {len(done)} already in {out.name}")
    streak = 0
    for i, (q, run) in enumerate(todo, 1):
        rec = to_record(q, run, choice, run_question(client, choice, cfg, q))
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        mark = {True: "✓", False: "✗", None: "!"}[rec["correct"]]
        detail = rec["error_kind"] or ", ".join(rec["failed"][:3])
        print(f"[{i}/{len(todo)}] {q['id']} run {run} {mark} M={rec['requests']} {detail}",
              flush=True)
        streak = streak + 1 if rec["error_kind"] == "rate_limit" else 0
        if streak >= args.max_rate_limits:
            print("Stopping: repeated 429 (daily quota?). Run again later; finished ones are kept.")
            return 2
        if i < len(todo):
            time.sleep(args.sleep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
