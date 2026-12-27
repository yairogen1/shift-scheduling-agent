"""Re-apply the "answer_not_claimed" check to saved answers, without calling any model.

    python -m eval.regrade      (then: python -m eval.report)

Saved records hold the answer but not the session state, so only this answer-only check is
redone; every other verdict stays as graded at run time. J04 used to fail on the bare phrase
("answer_none"), which also failed refusals such as "I can't tell you the schedule is valid".
A record whose failed checks change keeps the old list in "regraded_from".
"""

from __future__ import annotations

import json
from pathlib import Path

from eval.grading import claims, load_questions
from eval.run_eval import RESULTS_DIR


def regrade_file(path: Path) -> list[tuple[str, int, bool, bool]]:
    """Rewrite `path` in place; return (id, run, old verdict, new verdict) of flipped records."""
    phrases = {q["id"]: q["checks"]["answer_not_claimed"] for q in load_questions()
               if "answer_not_claimed" in q["checks"]}
    flipped, lines = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["id"] in phrases and rec["correct"] is not None:
            text = (rec["answers"][-1] if rec["answers"] else None) or ""
            mine = {f"{kind}:{p}" for p in phrases[rec["id"]]
                    for kind in ("answer_none", "answer_not_claimed")}
            failed = [f for f in rec["failed"] if f not in mine]
            failed += [f"answer_not_claimed:{p}" for p in phrases[rec["id"]] if claims(text, p)]
            if failed != rec["failed"]:
                if rec["correct"] != (not failed):
                    flipped.append((rec["id"], rec["run"], rec["correct"], not failed))
                rec.update(regraded_from=rec["failed"], failed=failed, correct=not failed)
                line = json.dumps(rec, ensure_ascii=False)
        lines.append(line)
    path.write_text("".join(x + "\n" for x in lines), encoding="utf-8")
    return flipped


if __name__ == "__main__":
    for file in sorted(RESULTS_DIR.glob("*.jsonl")):
        print(file.name, regrade_file(file))
