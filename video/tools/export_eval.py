"""Export the evaluation numbers the video shows and says.

Uses the same code as the report and the landing page (eval.report.summarize,
scripts.model_selection.score_model), so the video can never disagree with them. "chosen" is the
team's decision from config.toml, "leader" the model with the highest weighted score. Re-run after
every evaluation run, then narrate.py and render.
c/n are run 1 of the frozen version. From the repo root:
    .venv/bin/python video/tools/export_eval.py
Writes video/src/data/eval.json.
"""

import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.grading import load_questions  # noqa: E402
from eval.report import QUESTION_TYPES, load_results, summarize  # noqa: E402
from scripts.build_landing import (  # noqa: E402
    CSP_METHODS,
    DEMO_URL,
    HOLDOUT,
    REPO_URL,
    RESULTS_DIR,
    md_table,
    overlap,
    short_name,
)
from scripts.model_selection import FINAL_DIR, hebrew_question_ids, score_model  # noqa: E402
from ui.model_choice import chosen_label  # noqa: E402

OUT = ROOT / "video" / "src" / "data" / "eval.json"
# "[spoken|shown]" pronunciation markup, see narrate.py ("סופר" alone is read as "sofer").
SPOKEN = {"Nemotron 3.5 Super": "נמוטרון [סוּפֶּר|סופר]",
          "Gemini 3.5 Flash-Lite": "[גֶ'מִינַי|Gemini] [פְלֶאשׁ|Flash] [לַייט|Lite]"}
SPOKEN_SHORT = {"Nemotron 3.5 Super": "[סוּפֶּר|סופר]",
                "Gemini 3.5 Flash-Lite": "[גֶ'מִינַי|Gemini]"}  # after the first mention


def pages_url(repo: str) -> str:
    owner, name = repo.rstrip("/").split("/")[-2:]
    return f"https://{owner}.github.io/{name}/"


def events() -> dict:
    """Phase-2 numbers (CSP comparison and Monte Carlo), read like the landing page reads them."""
    path = RESULTS_DIR / "csp_comparison.md"
    methods = {}
    for r in md_table(path, after="## Summary"):
        c, n = (int(x) for x in r["correct"].split("/"))
        methods[CSP_METHODS[r["method"]][1]] = {
            "c": c, "n": n, "median_s": float(r["median s"]),
            "explains": r["explains a missing worker"]}
    # The single-absence repair ("absent this morning"): changes per method.
    absent = {r["method"]: int(r["changes"]) for r in md_table(path, after="## Per scenario")
              if "absent this morning" in r["scenario"] and r["changes"].isdigit()}
    mc = {r["method"]: r for r in md_table(RESULTS_DIR / "monte_carlo.md")}["agent"]
    handled, total = (int(x) for x in mc["events handled"].split("/"))
    failures = [e for line in (RESULTS_DIR / "monte_carlo" / "agent.jsonl").open(encoding="utf-8")
                for e in json.loads(line)["events"] if e.get("outcome") == "failed"]
    return {"methods": methods, "absent_changes": absent,
            "mc_agent": {"handled": handled, "events": total, "failed": int(mc["failed"]),
                         "weeks": mc["all events handled c/R"], "wilson": mc["Wilson 95%"],
                         "failures": [{"type": e["type"], "message": e["message_he"],
                                       "changes": e["changes"], "needed": e["truth_changes"]}
                                      for e in failures]}}


def main() -> None:
    results = load_results(FINAL_DIR)
    holdout = tomllib.loads(HOLDOUT.read_text(encoding="utf-8"))
    hebrew_ids = hebrew_question_ids()
    n_questions = len(load_questions())
    models = []
    for label, recs in results.items():
        s = score_model(recs, hebrew_ids)
        rows = summarize(recs)["rows"]
        short = short_name(label)
        models.append({
            "label": label, "short": short, "spoken": SPOKEN.get(short, short),
            "spoken_short": SPOKEN_SHORT.get(short, short),
            "c": s["c"], "n": s["n"], "lo": round(s["lo"], 6), "hi": round(s["hi"], 6),
            "median_s": s["median_s"], "S": s["S"],
            "holdout": holdout["models"][label]["run1"],
            "holdout_review": holdout["codex_review"]["execution_and_answer"][label]["run1"],
            "types": {t: {"c": rows[t]["c"], "R": rows[t]["R"]} for t in QUESTION_TYPES},
        })
    leader = max(models, key=lambda m: m["S"])
    chosen = next(m for m in models if m["label"] == chosen_label())
    other = next(m for m in models if m is not chosen)
    fast, slow = sorted(models, key=lambda m: m["median_s"])
    data = {
        "n_questions": n_questions,
        "runs_per_question": max(r["run"] for recs in results.values() for r in recs),
        "holdout": {"n": holdout["questions"]},
        "models": sorted(models, key=lambda m: m["short"]),
        "chosen": chosen["short"],
        "leader": leader["short"],
        "faster": fast["short"],
        "overlap": overlap((chosen["lo"], chosen["hi"]), (other["lo"], other["hi"])),
        "speedup": round(slow["median_s"] / fast["median_s"], 1),
        "events": events(),
        "links": {"repo": REPO_URL, "demo": DEMO_URL, "pages": pages_url(REPO_URL)},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in data.items() if k != "models"}, ensure_ascii=False),
          [(m["short"], f'{m["c"]}/{m["n"]}', m["S"]) for m in models])


if __name__ == "__main__":
    main()
