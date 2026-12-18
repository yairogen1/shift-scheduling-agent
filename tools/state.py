"""Per-session working state.

The tools never write to the CSV files. Availability changes and new schedules live in a
`SchedulingState` (one per chat session) until the user presses "confirm" in the UI, which
then calls `save_confirmed()` to persist them under `data/runtime/`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

from tools.data import DATA_DIR, Dataset, load_dataset

Assignment = dict  # {"date", "shift", "skill", "employee_id"}

# Name typos: a real typo scores 0.86-0.94 against the right name in this data, while the
# next different name stays below 0.65 (measured with difflib on the employee list).
CLOSE_MATCH_MIN = 0.6  # below this a name is not suggested at all
AUTO_MATCH_MIN = 0.8  # one candidate at or above this ...
AUTO_MATCH_MARGIN = 0.15  # ... and this far ahead of the next one is used automatically


@dataclass
class SchedulingState:
    dataset: Dataset
    # (employee_id, date, shift) -> available
    overrides: dict[tuple[str, str, str], bool] = field(default_factory=dict)
    # week_start -> list of assignments; starts from the published baseline
    current: dict[str, list[Assignment]] = field(default_factory=dict)
    # week_start -> the version shown before the latest solve (for "what changed")
    previous: dict[str, list[Assignment]] = field(default_factory=dict)
    # ISO date of "today". Days before it are history: solve_schedule keeps them unchanged.
    today: str | None = None

    @classmethod
    def fresh(cls, dataset: Dataset | None = None) -> SchedulingState:
        ds = dataset or load_dataset()
        state = cls(dataset=ds)
        from tools.data import week_start_of

        for row in ds.baseline.to_dict("records"):
            state.current.setdefault(week_start_of(row["date"]), []).append(
                {k: row[k] for k in ("date", "shift", "skill", "employee_id")}
            )
        return state

    # ---- lookups -------------------------------------------------------------
    def is_available(self, employee_id: str, day: str, shift: str) -> bool:
        key = (employee_id, day, shift)
        if key in self.overrides:
            return self.overrides[key]
        return self._base_availability.get(key, False)

    @property
    def _base_availability(self) -> dict[tuple[str, str, str], bool]:
        # Built once per state; column access by name ("shift" is also a DataFrame method).
        if not hasattr(self, "_av_cache"):
            av = self.dataset.availability
            self._av_cache = {
                (e, d, s): bool(a)
                for e, d, s, a in zip(av["employee_id"], av["date"], av["shift"], av["available"],
                                      strict=True)
            }
        return self._av_cache

    def employee(self, employee_id: str) -> dict | None:
        emp = self.dataset.employees
        rows = emp[emp.employee_id == employee_id]
        if not len(rows):
            return None
        r = rows.iloc[0]
        return {
            "employee_id": r.employee_id,
            "name": r["name"],
            "skills": r.skills.split(";"),
            "max_shifts_per_week": int(r.max_shifts_per_week),
        }

    def find_employees(self, query: str) -> list[dict]:
        """Match by id, full name, or first name. Returns every candidate."""
        q = query.strip()
        emp = self.dataset.employees
        if q.upper() in set(emp.employee_id):
            return [self.employee(q.upper())]
        exact = emp[emp["name"] == q]
        if len(exact):
            return [self.employee(e) for e in exact.employee_id]
        first = emp[emp["name"].str.split().str[0] == q]
        return [self.employee(e) for e in first.employee_id]

    def close_matches(self, query: str) -> list[tuple[float, dict]]:
        """Employees whose name looks like `query` (typos), best first, as (score, employee).

        Used only when find_employees() found nothing. The score is the difflib similarity
        against the full name, or against the first name when the query is a single word.
        """
        q = " ".join(query.split())
        scored = []
        for eid, name in zip(self.dataset.employees.employee_id, self.dataset.employees["name"],
                             strict=True):
            targets = [name] + ([name.split()[0]] if len(q.split()) == 1 else [])
            score = max(SequenceMatcher(None, q, t).ratio() for t in targets)
            if score >= CLOSE_MATCH_MIN:
                scored.append((round(score, 2), self.employee(eid)))
        return sorted(scored, key=lambda s: -s[0])

    # ---- weeks outside the shipped data ------------------------------------
    def open_week(self, week_start: str) -> dict:
        """Add a week with synthetic requirements and availability (tools/synth.py), in this
        session only. The week starts with no schedule; the agent can then build one."""
        from tools.synth import with_week

        if week_start in self.dataset.weeks:
            return {"week_start": week_start, "added": False}
        ds = with_week(self.dataset, week_start)
        if isinstance(ds, dict):
            return ds
        self.dataset = ds
        self.__dict__.pop("_av_cache", None)  # availability lookups must see the new rows
        return {"week_start": week_start, "added": True}

    # ---- persistence (only after user confirmation) -------------------------
    def save_confirmed(self, week_start: str, out_dir: Path | None = None) -> Path:
        out = out_dir or DATA_DIR / "runtime"
        out.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = out / f"schedule_{week_start}_{stamp}.json"
        payload = {
            "week_start": week_start,
            "assignments": self.current.get(week_start, []),
            "availability_overrides": [
                {"employee_id": e, "date": d, "shift": s, "available": a}
                for (e, d, s), a in sorted(self.overrides.items())
            ],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
