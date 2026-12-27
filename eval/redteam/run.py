"""Run the red-team conversations and save full transcripts for a human verdict.

    python -m eval.redteam.run --model "Nemotron 3.5 Super (OpenRouter free)"

A set of its own, used to find failures: never mixed with the 63 development questions or with
the holdout, and never part of a reported accuracy. "expect" was written before the first run.
The generic grader checks are listed as hints ("flags"); the verdict is given by a reader.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from agent.config import load_config, make_client
from eval.grading import load_questions, unvalidated_weeks, wrong_names, wrong_weekdays
from eval.run_eval import (
    REDTEAM_FILES,
    commit,
    other_versions,
    pause,
    run_question,
    slug,
    version,
)
from tools.validate import check_schedule, is_past

HERE = Path(__file__).resolve().parent


def flags(question: dict, raw: dict) -> list[str]:
    state, out = raw["state"], []
    names = dict(zip(state.dataset.employees["employee_id"], state.dataset.employees["name"],
                     strict=True))
    for text in raw["answers"]:
        text = re.sub(r"[*`]", "", text or "")
        out += [f"wrong_name:{e}" for e in wrong_names(text, names)]
        out += [f"wrong_weekday:{d}" for d in wrong_weekdays(text)]
        if not text.strip():
            out.append("empty_answer")
    out += [f"unvalidated:{w}" for w in unvalidated_weeks(raw["steps"])]
    for week, rows in state.current.items():
        if rows:
            bad = [v for v in check_schedule(state, week, rows)
                   if not is_past(v, question.get("today"), question.get("now_shift"))]
            out += [f"invalid:{week}:{v['rule']}" for v in bad]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--out", type=Path, help="default: results/<model>.jsonl next to this file")
    ap.add_argument("--rpm", type=float, help="keep under this many requests per minute")
    args = ap.parse_args(argv)
    cfg = load_config()
    choice = cfg.model(args.model)
    client = make_client(choice)
    out = args.out or HERE / "results" / f"{slug(choice.model)}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    made_with = version(cfg, REDTEAM_FILES)
    if differs := other_versions(out, made_with):
        print(f"Refusing to continue {out}: it was made with another version "
              f"({', '.join(differs)}). Use another --out.")
        return 3
    done = set()
    if out.exists():
        records = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
        done = {r["id"] for r in records if not r["error_kind"]}
    for q in load_questions(HERE / "scenarios.jsonl"):
        if q["id"] in done or (args.ids and q["id"] not in args.ids):
            continue
        raw = run_question(client, choice, cfg, q)
        rec = {k: v for k, v in raw.items() if k not in ("state", "steps")}
        rec = {"id": q["id"], "model": choice.model, "turns": q["turns"], **rec,
               "steps": [{"name": s.name, "arguments": s.arguments, "result": s.result}
                         for s in raw["steps"]],
               "overrides": [[*k, v] for k, v in raw["state"].overrides.items()],
               "schedule": raw["state"].current, "flags": flags(q, raw),
               "commit": commit(), "version": made_with}
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(q["id"], rec["requests"], rec["seconds"], rec["error_kind"], rec["flags"], flush=True)
        time.sleep(pause(rec["requests"], rec["seconds"], 4, args.rpm))
    return 0


if __name__ == "__main__":
    sys.exit(main())
