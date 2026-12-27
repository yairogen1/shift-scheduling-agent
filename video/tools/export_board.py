"""Export the real baseline schedule (and a few config values) as JSON for the video.

The intro scene fills the board with the actual week from data/, so the names, skills and
cell counts on screen are the project's data, not invented. Run from the repo root:
    .venv/bin/python video/tools/export_board.py
"""

import csv
import json
import tomllib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "video" / "src" / "data" / "board.json"
SHIFTS = ["morning", "evening", "night"]
SKILL_ORDER = {"supervisor": 0, "forklift": 1, "picker": 2}


def main() -> None:
    with open(ROOT / "data" / "employees.csv", encoding="utf-8") as f:
        names = {row["employee_id"]: row["name"] for row in csv.DictReader(f)}
    cells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    with open(ROOT / "data" / "schedule_baseline.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cells[(row["date"], row["shift"])].append(
                {"id": row["employee_id"], "name": names[row["employee_id"]], "skill": row["skill"]}
            )
    dates = sorted({d for d, _ in cells})
    board = {
        "week_start": dates[0],
        "employees": len(names),
        "dates": dates,
        "shifts": SHIFTS,
        "cells": [
            [sorted(cells[(d, s)], key=lambda p: SKILL_ORDER[p["skill"]]) for s in SHIFTS]
            for d in dates
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(board, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(dates)} days, {len(names)} employees")

    # Config values the architecture scene shows (max_steps, the model entries it swaps).
    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    by_label = {m["label"]: m for m in cfg["models"]}
    compared = [by_label[label] for label in cfg["app"]["shown_models"]]  # default first
    config = {"max_steps": cfg["app"]["max_steps"], "today": cfg["app"]["today"],
              "models": [{k: m[k] for k in ("label", "provider", "model")} for m in compared]}
    (OUT.parent / "config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
