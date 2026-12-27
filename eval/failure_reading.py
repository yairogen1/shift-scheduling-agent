"""The reading of the chosen model's failed runs (guidelines, section 7), kept as data.

eval/results/final/super_failure_reading.csv has one row per run that the frozen grader failed. The
first four classes are the course's. The rest are kept apart instead of being forced into them. The
reading was done by Claude, a language model, and changes no score: the official result stays the
grader's. tests/test_failure_reading.py checks that the file covers exactly the failed runs.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

READING_FILE = "super_failure_reading.csv"
# class -> (English, Hebrew)
COURSE = {
    "wrong_argument": ("wrong argument", "ארגומנט שגוי"),
    "no_tool": ("did not call the tool", "לא קרא לכלי"),
    "wrong_tool": ("called the wrong tool", "כלי לא נכון"),
    "made_up": ("made up the answer", "המציא תשובה"),
}
OUTSIDE = {
    "grader_wrong": ("wrongly failed by the grader", "פסילה שגויה של הבודק"),
    "empty": ("empty answer", "תשובה ריקה"),
    "other": ("fits none of the four", "לא מתאים לארבע הקטגוריות"),
}


def read(folder: Path) -> list[dict[str, str]]:
    with (folder / READING_FILE).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if unknown := {r["class"] for r in rows} - COURSE.keys() - OUTSIDE.keys():
        raise ValueError(f"unknown classes in {READING_FILE}: {sorted(unknown)}")
    return rows


def counts(folder: Path) -> Counter[str]:
    return Counter(r["class"] for r in read(folder))


def hebrew_summary(folder: Path, classes: dict[str, tuple[str, str]]) -> str:
    n = counts(folder)
    return ", ".join(f"{he} {n[c]}" for c, (_, he) in classes.items())
