"""Synthetic requirements and availability for one week (no files written).

The shipped data covers two weeks. The app can open any later week: it builds that week's rows
here, with the same staffing table and the same availability habits as data/generate.py, and
adds them to the session's in-memory Dataset. data/*.csv never change.
"""

from __future__ import annotations

import random
from datetime import date

import pandas as pd

from tools.data import SHIFTS, Dataset, week_dates

SEED = 7
NO_NIGHTS = {"E07", "E11", "E17"}
NO_FRIDAYS = {"E12", "E19"}
FRIDAY_FORKLIFTS = {"E01", "E03", "E08", "E16"}  # always free on Friday: tight on purpose
DAY_OFF_P = 0.12  # an employee takes the whole day off
SHIFT_OFF_P = 0.06  # an employee cannot do one shift

# (picker, forklift, supervisor) per shift
WEEKDAY = {"morning": (3, 1, 1), "evening": (3, 1, 1), "night": (2, 1, 1)}
FRIDAY = {"morning": (3, 2, 1), "evening": (2, 1, 1), "night": (1, 1, 1)}
SATURDAY = {"morning": (2, 1, 1), "evening": (2, 1, 1), "night": (1, 1, 1)}


def week_rows(week_start: str, employee_ids: list[str],
              rng: random.Random) -> tuple[list[tuple], list[tuple]]:
    """(requirement rows, availability rows) of one week, drawing from `rng` in a fixed order."""
    requirements, availability = [], []
    for i, day in enumerate(week_dates(week_start)):
        table = FRIDAY if i == 5 else SATURDAY if i == 6 else WEEKDAY
        for shift in SHIFTS:
            for skill, count in zip(("picker", "forklift", "supervisor"), table[shift],
                                    strict=True):
                requirements.append((day, shift, skill, count))
        for eid in employee_ids:
            day_off = rng.random() < DAY_OFF_P
            for shift in SHIFTS:
                ok = not day_off and rng.random() > SHIFT_OFF_P
                if shift == "night" and eid in NO_NIGHTS:
                    ok = False
                if i == 5:
                    if eid in NO_FRIDAYS:
                        ok = False
                    elif eid in FRIDAY_FORKLIFTS:
                        ok = True
                availability.append((eid, day, shift, int(ok)))
    return requirements, availability


def with_week(ds: Dataset, week_start: str) -> Dataset | dict:
    """A copy of `ds` that also has `week_start` (a Sunday, ISO). Seeded by the date, so the
    same week always gets the same data. Returns {"error": ...} on a bad week."""
    try:
        d = date.fromisoformat(week_start)
    except (TypeError, ValueError):
        return {"error": f"bad date {week_start!r}; expected YYYY-MM-DD"}
    if (d.weekday() + 1) % 7 != 0:
        return {"error": f"{week_start} is not a Sunday; weeks start on Sunday"}
    if week_start in ds.weeks:
        return ds
    rng = random.Random(f"{SEED}:{week_start}")
    req, av = week_rows(week_start, list(ds.employees["employee_id"]), rng)
    req_df = pd.DataFrame(req, columns=["date", "shift", "skill", "count"])
    av_df = pd.DataFrame(av, columns=["employee_id", "date", "shift", "available"])
    return Dataset(
        employees=ds.employees,
        availability=pd.concat([ds.availability, av_df], ignore_index=True),
        requirements=pd.concat([ds.requirements, req_df], ignore_index=True),
        baseline=ds.baseline,
    )
