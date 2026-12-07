"""Pure helpers that turn a SchedulingState into tables for the UI (no Streamlit here, so
they are unit-tested)."""

from __future__ import annotations

from datetime import date

import pandas as pd

from tools.data import DAY_NAMES_HE, SHIFT_NAMES_HE, SHIFTS, SKILL_NAMES_HE, SKILLS, week_dates
from tools.state import SchedulingState

SKILL_COLORS = {"forklift": "#fde2c4", "picker": "#d4ecd8", "supervisor": "#d6e4f5"}
CHANGED_STYLE = "background-color: #fff3a0; font-weight: 700; border: 2px solid #e0a800"


def day_label(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{DAY_NAMES_HE[(d.weekday() + 1) % 7]} {d.day}/{d.month}"


def _cells(state: SchedulingState, assignments: list[dict]) -> dict[tuple, set[str]]:
    cells: dict[tuple, set[str]] = {}
    for a in assignments:
        cells.setdefault((a["shift"], a["skill"], a["date"]), set()).add(a["employee_id"])
    return cells


def _name(state: SchedulingState, employee_id: str) -> str:
    emp = state.employee(employee_id)
    return f"{emp['name']} ({employee_id})" if emp else employee_id


def schedule_grid(state: SchedulingState, week_start: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rows = shift x skill, columns = days. Returns (names grid, changed-mask grid).

    A cell is "changed" when its set of employees differs from the version before the
    latest solve (`state.previous`). Without a previous version nothing is marked.
    """
    days = week_dates(week_start)
    now = _cells(state, state.current.get(week_start, []))
    # A first build (empty previous version) is not a "change": mark nothing.
    before = (_cells(state, state.previous[week_start])
              if state.previous.get(week_start) else None)
    index = pd.MultiIndex.from_tuples(
        [(SHIFT_NAMES_HE[s], SKILL_NAMES_HE[k]) for s in SHIFTS for k in SKILLS],
        names=["משמרת", "תפקיד"])
    columns = [day_label(d) for d in days]
    names, changed = [], []
    for s in SHIFTS:
        for k in SKILLS:
            row_n, row_c = [], []
            for d in days:
                ids = now.get((s, k, d), set())
                row_n.append("\n".join(sorted(_name(state, e) for e in ids)) or "—")
                row_c.append(before is not None and ids != before.get((s, k, d), set()))
            names.append(row_n)
            changed.append(row_c)
    return (pd.DataFrame(names, index=index, columns=columns),
            pd.DataFrame(changed, index=index, columns=columns))


def grid_styles(changed: pd.DataFrame) -> pd.DataFrame:
    """CSS per cell: background by skill, plus a highlight for changed cells."""
    skill_by_label = {v: k for k, v in SKILL_NAMES_HE.items()}
    styles = changed.copy().astype(object)
    for (shift_he, skill_he), row in changed.iterrows():
        base = f"background-color: {SKILL_COLORS[skill_by_label[skill_he]]}"
        for col, is_changed in row.items():
            styles.loc[(shift_he, skill_he), col] = CHANGED_STYLE if is_changed else base
    return styles


def schedule_csv(state: SchedulingState, week_start: str) -> bytes:
    """One row per assignment, Hebrew labels included. UTF-8 with BOM so Excel shows Hebrew."""
    rows = []
    for a in sorted(state.current.get(week_start, []),
                    key=lambda a: (a["date"], SHIFTS.index(a["shift"]), a["skill"])):
        emp = state.employee(a["employee_id"]) or {"name": ""}
        rows.append({
            "date": a["date"], "day": day_label(a["date"]).split()[0],
            "shift": a["shift"], "shift_he": SHIFT_NAMES_HE[a["shift"]],
            "skill": a["skill"], "skill_he": SKILL_NAMES_HE[a["skill"]],
            "employee_id": a["employee_id"], "name": emp["name"],
        })
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig")


RULE_NAMES_HE = {
    "coverage": "חוסר בכיסוי",
    "skill": "עובד בלי הכישור הנדרש",
    "availability": "עובד לא זמין",
    "one_shift_per_day": "יותר ממשמרת אחת ביום",
    "max_shifts_per_week": "חריגה ממספר המשמרות השבועי",
    "rest_after_night": "בוקר מיד אחרי לילה",
    "unknown_employee": "עובד לא מוכר",
    "bad_slot": "משמרת או תאריך לא תקינים",
}


def violation_text(state: SchedulingState, v: dict) -> str:
    """One Hebrew line per violation returned by validate_schedule."""
    parts = [RULE_NAMES_HE.get(v["rule"], v["rule"])]
    if "employee_id" in v:
        parts.append(_name(state, v["employee_id"]))
    if "date" in v:
        parts.append(day_label(v["date"]))
    if "shift" in v:
        parts.append(SHIFT_NAMES_HE.get(v["shift"], v["shift"]))
    if "skill" in v:
        parts.append(SKILL_NAMES_HE.get(v["skill"], v["skill"]))
    if "detail" in v:
        parts.append(f"({v['detail']})")
    return " · ".join(parts)
