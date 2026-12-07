"""Generate the synthetic warehouse data (fixed seed, fully reproducible).

    python data/generate.py

Writes employees.csv, availability.csv, requirements.csv and schedule_baseline.csv (the
"currently published" schedule of week 1, produced by the solver itself).

Cases planted on purpose (the evaluation set relies on them):
  * Friday forklift is tight: 4 forklift slots and exactly 4 forklift operators available.
    Making any of them unavailable on Friday leaves no valid schedule.
  * Two employees share the first name "יוסי".
  * A few employees never work nights; E12 and E19 never work Fridays.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.data import SHIFTS, load_dataset, week_dates  # noqa: E402

SEED = 7
WEEKS = ["2027-01-03", "2027-01-10"]  # Sundays

EMPLOYEES = [
    # id, name, skills, max shifts per week
    ("E01", "דנה כהן", "forklift;picker", 5),
    ("E02", "יוסי כהן", "picker", 5),
    ("E03", "יוסי לוי", "forklift", 5),
    ("E04", "משה פרץ", "picker;supervisor", 5),
    ("E05", "נועה ביטון", "supervisor", 5),
    ("E06", "אבי מזרחי", "picker", 5),
    ("E07", "רונית אזולאי", "picker", 4),
    ("E08", "עומר שפירא", "forklift;picker", 5),
    ("E09", "מיכל אברהם", "picker;supervisor", 5),
    ("E10", "איתי דהן", "picker", 6),
    ("E11", "שירה גולן", "picker", 4),
    ("E12", "אלון רוזן", "forklift", 5),
    ("E13", "תמר חדד", "picker", 5),
    ("E14", "גיא פרידמן", "supervisor", 5),
    ("E15", "ליאת עמר", "picker", 5),
    ("E16", "רועי בן דוד", "forklift;picker", 6),
    ("E17", "הילה וקנין", "picker", 4),
    ("E18", "עידן סויסה", "picker;supervisor", 5),
    ("E19", "נטע קליין", "forklift", 5),
    ("E20", "דוד אוחיון", "picker", 5),
    ("E21", "יעל שטרן", "supervisor", 5),
    ("E22", "בן טל", "picker", 5),
]
NO_NIGHTS = {"E07", "E11", "E17"}
NO_FRIDAYS = {"E12", "E19"}

# (picker, forklift, supervisor) per shift
WEEKDAY = {"morning": (3, 1, 1), "evening": (3, 1, 1), "night": (2, 1, 1)}
FRIDAY = {"morning": (3, 2, 1), "evening": (2, 1, 1), "night": (1, 1, 1)}
SATURDAY = {"morning": (2, 1, 1), "evening": (2, 1, 1), "night": (1, 1, 1)}


def build(seed: int = SEED) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rng = random.Random(seed)
    employees = pd.DataFrame(EMPLOYEES,
                             columns=["employee_id", "name", "skills", "max_shifts_per_week"])

    requirements, availability = [], []
    for week in WEEKS:
        for i, day in enumerate(week_dates(week)):
            table = FRIDAY if i == 5 else SATURDAY if i == 6 else WEEKDAY
            for shift in SHIFTS:
                for skill, count in zip(("picker", "forklift", "supervisor"), table[shift],
                                        strict=True):
                    requirements.append((day, shift, skill, count))
            for eid, *_ in EMPLOYEES:
                day_off = rng.random() < 0.12
                for shift in SHIFTS:
                    ok = not day_off and rng.random() > 0.06
                    if shift == "night" and eid in NO_NIGHTS:
                        ok = False
                    if i == 5:  # Friday: forklift operators are tight on purpose
                        if eid in NO_FRIDAYS:
                            ok = False
                        elif eid in {"E01", "E03", "E08", "E16"}:
                            ok = True
                    availability.append((eid, day, shift, int(ok)))

    req = pd.DataFrame(requirements, columns=["date", "shift", "skill", "count"])
    av = pd.DataFrame(availability, columns=["employee_id", "date", "shift", "available"])
    return employees, av, req


def main() -> None:
    out = ROOT / "data"
    employees, av, req = build()
    employees.to_csv(out / "employees.csv", index=False)
    av.to_csv(out / "availability.csv", index=False)
    req.to_csv(out / "requirements.csv", index=False)
    (out / "schedule_baseline.csv").unlink(missing_ok=True)

    # The published schedule of week 1 is whatever the solver produces from scratch.
    from tools.solver import solve_schedule
    from tools.state import SchedulingState

    state = SchedulingState.fresh(load_dataset(out))
    for week in WEEKS:
        result = solve_schedule(state, week)
        assert result["status"] == "ok", f"generated week {week} is infeasible: {result}"
    pd.DataFrame(state.current[WEEKS[0]]).to_csv(out / "schedule_baseline.csv", index=False)
    print(f"employees={len(employees)} availability_rows={len(av)} requirement_rows={len(req)} "
          f"baseline_assignments={len(state.current[WEEKS[0]])}")


if __name__ == "__main__":
    main()
