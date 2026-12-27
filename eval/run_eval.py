"""Run the evaluation questions against real models and save one JSON line per run.

    python -m eval.run_eval --model "Nemotron 3 Ultra (OpenRouter free)" --runs 1
    python -m eval.run_eval --model nvidia/nemotron-3.5-super-vl:free --ids L01 A03

Every question starts from a fresh session state; multi-turn questions are sent turn by turn
with the chat history, exactly like the app does. Results are appended to
eval/results/final/<model-slug>.jsonl and the script resumes: a (question, run) pair that
already has a graded line is skipped, so a run interrupted by the provider's daily quota can
simply be started again the next day. Every line carries the version it was made with (commit,
and hashes of the agent, the questions and the grader); the script refuses to continue a file
made with another version, so two versions can never be mixed into one score.

Every line also keeps what each tool returned and the final session state, so an answer can be
checked against the facts later, and graded again without replaying anything.

Provider errors (429, connection, ...) are recorded with `error_kind` and are NOT graded:
they say nothing about the model's ability and are reported separately.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from agent.config import AppConfig, ModelChoice, load_config, make_client
from agent.loop import run_agent
from agent.prompt import build_system_prompt
from eval.grading import Step, grade, load_questions
from tools.state import SchedulingState

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "eval" / "results"  # *.jsonl directly in it: the December development runs
FINAL_DIR = RESULTS_DIR / "final"  # runs of the frozen version
VERSION_FILES = {  # what each hash covers
    "agent_sha": ("agent/*.py", "tools/*.py", "data/*.csv", "requirements.txt"),
    "questions_sha": ("eval/questions.jsonl",),
    "grader_sha": ("eval/grading.py",),
    "runner_sha": ("eval/run_eval.py",),
}
REDTEAM_FILES = {**VERSION_FILES, "questions_sha": ("eval/redteam/scenarios.jsonl",),
                 "runner_sha": ("eval/run_eval.py", "eval/redteam/run.py")}
PROVIDER_ERRORS = {"rate_limit", "auth", "connection", "provider"}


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


def version(cfg: AppConfig, files: dict[str, tuple] = VERSION_FILES) -> dict:
    """Identifies the code and settings behind a result."""
    out = {}
    for key, patterns in files.items():
        digest = hashlib.sha1()
        for path in sorted(p for pattern in patterns for p in ROOT.glob(pattern)):
            digest.update(path.relative_to(ROOT).as_posix().encode() + path.read_bytes())
        out[key] = digest.hexdigest()[:10]
    out["settings"] = {"temperature": cfg.temperature, "max_steps": cfg.max_steps,
                       "today": cfg.today, "now_shift": cfg.now_shift}
    return out


def commit() -> str:
    """The checked-out commit; "+dirty" when tracked files differ from it."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              check=False).stdout.strip()
    # Result files grow during a run, so they do not count as a change of the code.
    changed = git("status", "--porcelain", "--untracked-files=no", "--", ".",
                  ":(exclude)eval/results", ":(exclude)eval/redteam/results")
    return (git("rev-parse", "--short=10", "HEAD") or "unknown") + ("+dirty" if changed else "")


def other_versions(path: Path, current: dict) -> list[str]:
    """What differs between `current` and the version of the lines already in `path`."""
    if not path.exists():
        return []
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            old = json.loads(line).get("version")
            out |= {"no version recorded"} if old is None else {
                k for k in current if old.get(k) != current[k]}
    return sorted(out)


def run_question(client, choice: ModelChoice, cfg: AppConfig, question: dict) -> dict:
    """One full conversation for one question. Returns the record to save (not yet graded)."""
    today = question.get("today", cfg.today)  # disruption questions happen mid-week
    # A question with its own "today" also sets its own "now_shift" (none = start of the day).
    now_shift = question.get("now_shift") if "today" in question else cfg.now_shift
    state = SchedulingState.fresh()
    state.today, state.now_shift = today, now_shift
    prompt = build_system_prompt(today, state.dataset.weeks, now_shift)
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


def to_record(question: dict, run: int, choice: ModelChoice, raw: dict,
              made_with: dict | None = None) -> dict:
    state = raw["state"]
    rec = {
        "id": question["id"], "category": question["category"], "run": run,
        "model": choice.model, "label": choice.label, "prompt_sha": raw["prompt_sha"],
        "time": datetime.now().isoformat(timespec="seconds"),
        "requests": raw["requests"], "seconds": raw["seconds"],
        "error_kind": raw["error_kind"], "error_message": raw["error_message"],
        "tool_calls": [{"name": s.name, "arguments": s.arguments,
                        "result_error": s.result.get("error"),
                        "status": s.result.get("status"),
                        "result": s.result} for s in raw["steps"]],
        "answers": raw["answers"],
        "final_state": state and {
            "overrides": [[*k, v] for k, v in sorted(state.overrides.items())],
            "schedule": state.current},
        **(made_with or {}),
    }
    if raw["error_kind"] in PROVIDER_ERRORS:
        rec["correct"], rec["failed"] = None, ["provider_error"]
    else:
        # max_steps / model_error are the agent's failure: grade them (they will fail).
        rec["correct"], rec["failed"] = grade(question, raw["state"], raw["steps"],
                                              raw["answers"][-1] if raw["answers"] else None)
    return rec


def pause(requests: int, seconds: float, sleep: float, rpm: float | None) -> float:
    """Seconds to wait after a question. With `rpm`, long enough for the question's own requests
    to stay under that average: a fixed pause is too short after a question with many tool calls."""
    return max(sleep, requests * 60 / rpm - seconds) if rpm else sleep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True, help="label or model id from config.toml")
    ap.add_argument("--runs", type=int, default=1, help="repetitions of every question")
    ap.add_argument("--ids", nargs="*", help="only these question ids")
    ap.add_argument("--sleep", type=float, default=4.0, help="seconds between questions")
    ap.add_argument("--rpm", type=float, help="also keep under this many requests per minute "
                    "on average (set it below the provider's limit)")
    ap.add_argument("--max-rate-limits", type=int, default=2,
                    help="stop after this many consecutive 429s or provider failures")
    ap.add_argument("--out-dir", type=Path, default=None,
                    help="write here instead of eval/results/final (e.g. for a pilot)")
    args = ap.parse_args(argv)

    cfg = load_config()
    choice = cfg.model(args.model)
    client = make_client(choice)
    questions = [q for q in load_questions() if not args.ids or q["id"] in args.ids]
    out_dir = args.out_dir or FINAL_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{slug(choice.model)}.jsonl"
    done = done_keys(out)
    made_with = {"version": version(cfg), "commit": commit()}
    if differs := other_versions(out, made_with["version"]):
        print(f"Refusing to continue {out}: it was made with another version "
              f"({', '.join(differs)}). Use another --out-dir, or move the old file away.")
        return 3

    todo = [(q, r) for r in range(1, args.runs + 1) for q in questions if (q["id"], r) not in done]
    print(f"{choice.label}: {len(todo)} to run, {len(done)} already in {out.name}")
    streak = 0
    for i, (q, run) in enumerate(todo, 1):
        rec = to_record(q, run, choice, run_question(client, choice, cfg, q), made_with)
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        mark = {True: "✓", False: "✗", None: "!"}[rec["correct"]]
        detail = rec["error_kind"] or ", ".join(rec["failed"][:3])
        print(f"[{i}/{len(todo)}] {q['id']} run {run} {mark} M={rec['requests']} {detail}",
              flush=True)
        streak = streak + 1 if rec["error_kind"] in ("rate_limit", "provider") else 0
        if streak >= args.max_rate_limits:
            print(f"Stopping: repeated {rec['error_kind']} (daily quota, or the provider is down). "
                  "Run again later; finished ones are kept.")
            return 2
        if i < len(todo):
            time.sleep(pause(rec["requests"], rec["seconds"], args.sleep, args.rpm))
    return 0


if __name__ == "__main__":
    sys.exit(main())
