"""Export the evaluation numbers the video shows and says.

Uses the same code as the report and the landing page (eval.report.summarize,
scripts.model_selection.score_model), so the video can never disagree with them. Re-run after
every evaluation run (e.g. after R=3), then narrate.py and render. From the repo root:
    .venv/bin/python video/tools/export_eval.py
Writes video/src/data/eval.json.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.grading import load_questions  # noqa: E402
from eval.report import QUESTION_TYPES, load_results, summarize  # noqa: E402
from scripts.build_landing import DEMO_URL, REPO_URL, overlap, short_name  # noqa: E402
from scripts.model_selection import hebrew_question_ids, score_model  # noqa: E402

OUT = ROOT / "video" / "src" / "data" / "eval.json"
# "[spoken|shown]" pronunciation markup, see narrate.py ("סופר" alone is read as "sofer").
SPOKEN = {"Nemotron 3.5 Super": "נמוטרון [סוּפֶּר|סופר]", "Nemotron 3 Ultra": "נמוטרון אולטרה"}


def pages_url(repo: str) -> str:
    owner, name = repo.rstrip("/").split("/")[-2:]
    return f"https://{owner}.github.io/{name}/"


def main() -> None:
    results = load_results()
    hebrew_ids = hebrew_question_ids()
    n_questions = len(load_questions())
    models = []
    for label, recs in results.items():
        s = score_model(recs, hebrew_ids)
        rows = summarize(recs)["rows"]
        short = short_name(label)
        models.append({
            "label": label, "short": short, "spoken": SPOKEN.get(short, short),
            "c": s["c"], "n": s["n"], "lo": round(s["lo"], 4), "hi": round(s["hi"], 4),
            "median_s": s["median_s"], "S": s["S"],
            "types": {t: {"c": rows[t]["c"], "R": rows[t]["R"]} for t in QUESTION_TYPES},
        })
    chosen = max(models, key=lambda m: m["S"])
    other = min(models, key=lambda m: m["S"])
    data = {
        "n_questions": n_questions,
        "runs_per_question": round(chosen["n"] / n_questions),
        "models": sorted(models, key=lambda m: m["short"]),
        "chosen": chosen["short"],
        "overlap": overlap((chosen["lo"], chosen["hi"]), (other["lo"], other["hi"])),
        "speedup": round(other["median_s"] / chosen["median_s"], 1),
        "links": {"repo": REPO_URL, "demo": DEMO_URL, "pages": pages_url(REPO_URL)},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in data.items() if k != "models"}, ensure_ascii=False),
          [(m["short"], f'{m["c"]}/{m["n"]}', m["S"]) for m in models])


if __name__ == "__main__":
    main()
