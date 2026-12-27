"""Per-session working state.

The tools never write to the CSV files. Availability changes and new schedules live in a
`SchedulingState` (one per chat session) until the user presses "confirm" in the UI, which
then calls `save_confirmed()` to persist them under `data/runtime/`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

from tools.data import DATA_DIR, Dataset, load_dataset

Assignment = dict  # {"date", "shift", "skill", "employee_id"}

# Name typos: a real typo scores 0.86-0.94 against the right name in this data, while the
# next different name stays below 0.65 (measured with difflib on the employee list). But a name
# that nobody has can score as high ("דני כהן" against דנה כהן: 0.86), so the AUTO_ values are
# used only to read; a write accepts nothing looser than spelling_variants().
CLOSE_MATCH_MIN = 0.6  # below this a name is not suggested at all
AUTO_MATCH_MIN = 0.8  # one candidate at or above this ...
AUTO_MATCH_MARGIN = 0.15  # ... and this far ahead of the next one is used by get_week

_FINAL_LETTERS = str.maketrans("ךםןףץ", "כמנפצ")


def _spelling_key(name: str) -> str:
    """Equal for two spellings of one name: final letter forms, a doubled yod or vav, spaces."""
    return re.sub("יי|וו", lambda m: m[0][0], " ".join(name.split()).translate(_FINAL_LETTERS))


@dataclass
class SchedulingState:
    dataset: Dataset
    # (employee_id, date, shift) -> available
    overrides: dict[tuple[str, str, str], bool] = field(default_factory=dict)
    # week_start -> list of assignments; starts from the published baseline
    current: dict[str, list[Assignment]] = field(default_factory=dict)
    # week_start -> the version shown before the latest solve (for "what changed")
    previous: dict[str, list[Assignment]] = field(default_factory=dict)
    # week_start -> the approved schedule (published, or saved with "approve") and the
    # availability changes it was approved with. What the manager goes back to when undoing.
    approved: dict[str, list[Assignment]] = field(default_factory=dict)
    approved_overrides: dict[str, dict[tuple[str, str, str], bool]] = field(default_factory=dict)
    # week_start -> assignments the user asked for in this session, kept by later solves
    pins: dict[str, list[dict]] = field(default_factory=dict)
    # weeks where an absence was cancelled: the next solve goes back toward `approved`
    undo_weeks: set[str] = field(default_factory=set)
    # ISO date of "today". Days before it are history: solve_schedule keeps them unchanged.
    today: str | None = None
    # The next shift to start today ("morning" / "evening" / "night"). Shifts of today before
    # it already started and are kept like past days. None or "morning": nothing of today yet.
    now_shift: str | None = None
    # resume(): week_start -> the approved file loaded; files that could not be used, and why
    loaded: dict[str, Path] = field(default_factory=dict)
    skipped: list[dict] = field(default_factory=list)

    @classmethod
    def fresh(cls, dataset: Dataset | None = None) -> SchedulingState:
        ds = dataset or load_dataset()
        state = cls(dataset=ds)
        from tools.data import week_start_of

        for row in ds.baseline.to_dict("records"):
            state.current.setdefault(week_start_of(row["date"]), []).append(
                {k: row[k] for k in ("date", "shift", "skill", "employee_id")}
            )
        state.approved = {week: list(rows) for week, rows in state.current.items()}
        return state

    @classmethod
    def resume(cls, dataset: Dataset | None = None,
               runtime_dir: Path | None = None) -> SchedulingState:
        """The published baseline, then for each week the latest schedule the manager approved
        ("אשר סידור" -> save_confirmed), with the availability it was approved with.

        Only availability dated inside the approved week is restored. A file that cannot be
        used is listed in `skipped` and never raises. fresh() stays the pure baseline, so the
        eval and the simulation do not depend on what was approved in the app.
        """
        from tools.data import week_dates

        state = cls.fresh(dataset)
        runtime = runtime_dir or DATA_DIR / "runtime"
        latest: dict[str, tuple[Path, dict]] = {}
        for path in sorted(runtime.glob("schedule_*.json")):  # the stamp sorts by time
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                week = payload["week_start"]
                opened = state.open_week(week)  # a week after the shipped data, if needed
                if "error" in opened:
                    raise ValueError(f"unknown week {week}: {opened['error']}")
                days = set(week_dates(week))
                assignments = [{k: a[k] for k in ("date", "shift", "skill", "employee_id")}
                               for a in payload["assignments"]]
                if not assignments or any(a["date"] not in days for a in assignments):
                    raise ValueError("no assignments, or one outside the week")
                overrides = {(o["employee_id"], o["date"], o["shift"]): bool(o["available"])
                             for o in payload.get("availability_overrides", [])
                             if o["date"] in days}
            except (OSError, ValueError, KeyError, TypeError) as exc:
                state.skipped.append({"file": path.name, "reason": str(exc)})
                continue
            latest[week] = (path, {"assignments": assignments, "overrides": overrides})
        for week, (path, data) in latest.items():
            state.current[week] = data["assignments"]
            state.overrides.update(data["overrides"])
            state.loaded[week] = path
            state._mark_approved(week)
        return state

    # ---- approval ------------------------------------------------------------
    def _week_overrides(self, week_start: str) -> dict[tuple[str, str, str], bool]:
        from tools.data import week_dates

        days = set(week_dates(week_start))
        return {k: v for k, v in self.overrides.items() if k[1] in days}

    def _mark_approved(self, week_start: str) -> None:
        self.approved[week_start] = list(self.current.get(week_start, []))
        self.approved_overrides[week_start] = self._week_overrides(week_start)

    def is_approved(self, week_start: str) -> bool:
        """Is what the session holds for this week exactly the approved version?"""
        rows = lambda a: sorted((x["date"], x["shift"], x["skill"], x["employee_id"])  # noqa: E731
                                for x in a)
        return (rows(self.current.get(week_start, [])) == rows(self.approved.get(week_start, []))
                and self._week_overrides(week_start)
                == self.approved_overrides.get(week_start, {}))

    def approval_problems(self, weeks: list[str]) -> list[dict]:
        """Rule violations the stored schedules would have if `weeks` were approved now.

        A week is checked next to the APPROVED neighbouring weeks, because those are what the
        next session loads. Checking it next to this session's unapproved changes let a Saturday
        night and the following Sunday morning of the same person be saved.
        """
        from tools.validate import check_schedule, is_past

        after = SchedulingState(self.dataset, dict(self.overrides), {
            **self.approved, **{w: self.current.get(w, []) for w in weeks}})
        return [v for w in weeks for v in check_schedule(after, w, after.current[w])
                if not is_past(v, self.today, self.now_shift)]

    def approve(self, weeks: list[str], out_dir: Path | None = None) -> dict:
        """Save `weeks` as approved, together. Nothing is saved if the result breaks a rule."""
        problems = self.approval_problems(weeks)
        if problems or not all(self.current.get(w) for w in weeks):
            return {"error": "the approved schedules would break a rule", "violations": problems}
        for week in weeks:
            self.loaded[week] = self.save_confirmed(week, out_dir)
            self._mark_approved(week)
        return {"saved": [self.loaded[w] for w in weeks]}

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

    def spelling_variants(self, query: str) -> list[dict]:
        """Employees whose full name, or else first name, is `query` spelled another way
        ("כהנ" = כהן, "קלין" = קליין). Used when find_employees() found nothing."""
        q = _spelling_key(query)
        ids, names = self.dataset.employees["employee_id"], self.dataset.employees["name"]
        for part in (str, lambda n: n.split()[0]):
            found = [e for e, n in zip(ids, names, strict=True) if _spelling_key(part(n)) == q]
            if q and found:
                return [self.employee(e) for e in found]
        return []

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
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")  # two approvals in one second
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
