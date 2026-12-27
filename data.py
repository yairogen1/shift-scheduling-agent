"""Constants and CSV loading for the shift-scheduling data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

SHIFTS = ["morning", "evening", "night"]
SKILLS = ["forklift", "picker", "supervisor"]
DAY_NAMES_HE = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"]
SHIFT_NAMES_HE = {"morning": "בוקר", "evening": "ערב", "night": "לילה"}
SKILL_NAMES_HE = {"forklift": "מלגזן", "picker": "מלקט", "supervisor": "אחראי משמרת"}


@dataclass(frozen=True)
class Dataset:
    employees: pd.DataFrame  # employee_id, name, skills (";"-joined), max_shifts_per_week
    availability: pd.DataFrame  # employee_id, date, shift, available (0/1)
    requirements: pd.DataFrame  # date, shift, skill, count
    baseline: pd.DataFrame  # date, shift, skill, employee_id (the currently published schedule)

    @property
    def weeks(self) -> list[str]:
        dates = sorted(self.requirements["date"].unique())
        return sorted({week_start_of(d) for d in dates})


def week_start_of(day: str) -> str:
    """Sunday on or before `day` (ISO string)."""
    d = date.fromisoformat(day)
    return (d - timedelta(days=(d.weekday() + 1) % 7)).isoformat()


def day_name(day: str) -> str:
    """Hebrew day name of an ISO date (tools return it so the model never computes it)."""
    return DAY_NAMES_HE[(date.fromisoformat(day).weekday() + 1) % 7]


def week_dates(week_start: str) -> list[str]:
    start = date.fromisoformat(week_start)
    return [(start + timedelta(days=i)).isoformat() for i in range(7)]


def load_dataset(data_dir: Path = DATA_DIR) -> Dataset:
    read = lambda name: pd.read_csv(data_dir / name, dtype=str)  # noqa: E731
    employees = read("employees.csv")
    employees["max_shifts_per_week"] = employees["max_shifts_per_week"].astype(int)
    availability = read("availability.csv")
    availability["available"] = availability["available"].astype(int)
    requirements = read("requirements.csv")
    requirements["count"] = requirements["count"].astype(int)
    baseline_path = data_dir / "schedule_baseline.csv"
    baseline = (
        read("schedule_baseline.csv")
        if baseline_path.exists()
        else pd.DataFrame(columns=["date", "shift", "skill", "employee_id"])
    )
    return Dataset(employees, availability, requirements, baseline)
