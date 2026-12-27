"""Model selection table (report part 3): weighted score S_i = sum_j w_j * s_ij.

Same method as the lesson 5 evaluation card: filter first, then score every remaining model
1-5 per criterion with the evidence next to the score. Every measured number comes from the
results of one folder: eval/results/final unless another one is named, and never the December
runs by accident. The provider facts (price, quota) come from eval/provider_facts.toml.

- tool calling: c/R of run 1, the primary measure of the evaluation;
- speed: median seconds of a graded conversation. The clock runs only inside the conversation,
  so pauses between questions (--sleep, --rpm) are not in it;
- Hebrew: answers to Hebrew questions that are in Hebrew and have no broken words (letters of
  another script inside a Hebrew word, or letters that are neither Hebrew nor Latin).

Usage:  .venv/bin/python -m scripts.model_selection [folder]
Writes: <folder>/model_selection.md
"""

from __future__ import annotations

import json
import re
import statistics
import sys
import tomllib
import unicodedata
from pathlib import Path

from eval.report import load_results, question_scores, wilson
from eval.run_eval import FINAL_DIR

FACTS = Path(__file__).resolve().parent.parent / "eval" / "provider_facts.toml"
QUESTIONS = Path(__file__).resolve().parent.parent / "eval" / "questions.jsonl"

# Weights sum to 1. Tool calling gets the most, as in the lesson 5 card: a wrong tool call
# means a wrong schedule. The other three matter for a manager using the app every day.
WEIGHTS = {"tool_calling": 0.4, "speed": 0.2, "hebrew": 0.2, "cost": 0.2}

# Median seconds per question (whole run, all requests) -> score.
SPEED_BUCKETS = [(5, 5), (10, 4), (20, 3), (40, 2)]  # (max seconds, score); slower = 1

HEBREW = re.compile(r"[֐-׿]")
LATIN = re.compile(r"[A-Za-z]")


def is_hebrew(text: str) -> bool:
    he, la = len(HEBREW.findall(text)), len(LATIN.findall(text))
    return he > 0 and he >= la


# "שיבוצyim", "liבוקר": two scripts inside one word. One prefix letter ("בCSV") is normal Hebrew.
_MIXED_WORD = re.compile(r"[א-ת]{2,}[A-Za-z]|[A-Za-z][א-ת]")


def clean_hebrew(text: str) -> bool:
    """In Hebrew, with no letters that do not belong in a Hebrew text."""
    foreign = any(ch.isalpha() and not unicodedata.name(ch, "").startswith(("HEBREW", "LATIN"))
                  for ch in text)
    return is_hebrew(text) and not foreign and not _MIXED_WORD.search(text)


def provider_facts(model_id: str) -> dict:
    facts = tomllib.loads(FACTS.read_text(encoding="utf-8"))
    if model_id not in facts:
        raise SystemExit(f"{FACTS.name} has no entry for {model_id}: add price, limits, source "
                         "and check date")
    return facts[model_id]


def hebrew_question_ids() -> set[str]:
    out = set()
    for line in QUESTIONS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            q = json.loads(line)
            if is_hebrew(" ".join(q["turns"])):
                out.add(q["id"])
    return out


def speed_score(median_s: float) -> int:
    return next((s for limit, s in SPEED_BUCKETS if median_s <= limit), 1)


def score_model(records: list[dict], hebrew_ids: set[str]) -> dict:
    graded = [r for r in records if r["correct"] is not None]
    first = question_scores(records, "first_run")
    c, n = int(sum(first.values())), len(first)
    facts = provider_facts(graded[0]["model"])
    lo, hi = wilson(c, n)
    seconds = [r["seconds"] for r in graded]
    median_s = statistics.median(seconds)
    answers = [((r["answers"] or [""])[-1] or "") for r in graded if r["id"] in hebrew_ids]
    answered = [a for a in answers if a.strip()]
    heb = sum(clean_hebrew(a) for a in answered)
    scores = {
        "tool_calling": round(1 + 4 * c / n, 1),
        "speed": speed_score(median_s),
        "hebrew": round(1 + 4 * heb / len(answered), 1),
        "cost": facts["cost_score"],
    }
    return {
        "c": c, "n": n, "lo": lo, "hi": hi,
        "median_s": median_s, "p90_s": sorted(seconds)[int(0.9 * len(seconds))],
        "heb": heb, "answered": len(answered), "empty": len(answers) - len(answered),
        "facts": facts,
        "scores": scores,
        "S": round(sum(WEIGHTS[k] * v for k, v in scores.items()), 2),
    }


def main(folder: Path = FINAL_DIR) -> None:
    assert abs(sum(WEIGHTS.values()) - 1) < 1e-9
    hebrew_ids = hebrew_question_ids()
    results = {label: recs for label, recs in load_results(folder).items()
               if any(r["correct"] is not None for r in recs)}
    if not results:
        raise SystemExit(f"no graded results in {folder}. Older runs are used only when their "
                         "folder is named explicitly.")
    models = {label: score_model(recs, hebrew_ids) for label, recs in results.items()}
    labels = list(models)
    head = "| criterion | weight | " + " | ".join(labels) + " |"
    sep = "|---|---|" + "---|" * len(labels)

    def row(name: str, key: str, evidence) -> str:
        cells = " | ".join(f"{models[m]['scores'][key]} ({evidence(models[m])})" for m in labels)
        return f"| {name} | {WEIGHTS[key]} | {cells} |"

    lines = [
        "# Model selection table",
        "",
        "Generated by `scripts/model_selection.py` from the results in this folder. Score 1-5 per",
        "criterion, evidence in brackets, S_i = sum_j w_j * s_ij.",
        "",
        "Filter (pass/fail, before scoring): free tier, supports tool calling (checked with",
        "`scripts/smoke_tool_calling.py`). The models below passed.",
        "",
        head, sep,
        row("tool calling reliability", "tool_calling",
            lambda m: f"{m['c']}/{m['n']}, run 1, Wilson [{m['lo']:.2f}, {m['hi']:.2f}]; "
                      "s = 1 + 4c/R"),
        row("speed", "speed",
            lambda m: f"median {m['median_s']:.1f} s per question, p90 {m['p90_s']:.1f} s"),
        row("Hebrew", "hebrew",
            lambda m: f"{m['heb']}/{m['answered']} answers in clean Hebrew"
                      f", {m['empty']} empty"),
        row("cost and quota", "cost", lambda m: f"{m['facts']['note']}; checked "
                                                f"{m['facts']['checked']}"),
        "| **S_i** | | " + " | ".join(f"**{models[m]['S']}**" for m in labels) + " |",
        "",
        "Speed buckets (median s -> score): "
        + ", ".join(f"<= {lim} -> {s}" for lim, s in SPEED_BUCKETS) + ", slower -> 1.",
    ]
    (folder / "model_selection.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else FINAL_DIR)
