"""Pure helpers that turn a SchedulingState into tables for the UI (no Streamlit here, so
they are unit-tested)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from html import escape

import pandas as pd

from tools.data import DAY_NAMES_HE, SHIFT_NAMES_HE, SHIFTS, SKILL_NAMES_HE, SKILLS, week_dates
from tools.state import SchedulingState

SKILL_ICONS = {"forklift": "forklift", "picker": "inventory_2", "supervisor": "badge"}
SHIFT_ICONS = {"morning": "wb_sunny", "evening": "wb_twilight", "night": "dark_mode"}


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


def without_schedule(state: SchedulingState, week_start: str) -> SchedulingState:
    """The same session with an empty board for this week, so only availability is drawn.
    `state` itself keeps its schedule, for the next build and for undo."""
    return replace(state, current={**state.current, week_start: []},
                   previous={**state.previous, week_start: []})


def schedule_html(state: SchedulingState, week_start: str) -> tuple[str, int]:
    """The weekly board as an HTML table with CSS classes (styled and animated in app.py).

    Returns (html, number of changed cells). Cells carry `skill-<id>`; changed cells also
    carry `changed`; each cell gets `--i` (its column) for the staggered entrance.
    """
    names, changed = schedule_grid(state, week_start)
    days = week_dates(week_start)
    head = "".join(f"<th>{escape(c)}</th>" for c in names.columns)
    rows = []
    for si, shift in enumerate(SHIFTS):
        for ki, skill in enumerate(SKILLS):
            label = names.index[si * len(SKILLS) + ki]
            cells = []
            if ki == 0:
                cells.append(f'<th class="shift shift-{shift}" rowspan="{len(SKILLS)}">'
                             f"{escape(label[0])}</th>")
            cells.append(f'<th class="role skill-{skill}">{escape(label[1])}</th>')
            for di in range(len(days)):
                text = names.iat[si * len(SKILLS) + ki, di]
                people = "".join(
                    f'<span class="person p-{escape(p.rsplit(" (", 1)[1][:-1])}" '
                    f'title="{escape(p)}">{escape(p.rsplit(" (", 1)[0])}</span>'
                    for p in text.split("\n") if p != "—") or '<span class="empty">—</span>'
                cls = f"skill-{skill}" + (" changed" if changed.iat[si * len(SKILLS) + ki, di]
                                         else "")
                cells.append(f'<td class="{cls}" style="--i:{di}">{people}</td>')
            rows.append(f'<tr class="{"group-start" if ki == 0 else ""}">{"".join(cells)}</tr>')
    table = (f'<table class="board"><colgroup><col class="c-shift"><col class="c-role">'
             f'{"<col>" * len(days)}</colgroup><thead><tr><th></th><th></th>{head}</tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table>')
    return table, int(changed.to_numpy().sum())


DAY_LETTERS_HE = ["א׳", "ב׳", "ג׳", "ד׳", "ה׳", "ו׳", "ש׳"]  # how Israelis abbreviate days
SHIFT_LETTERS_HE = {"morning": "ב", "evening": "ע", "night": "ל"}


def roster_html(state: SchedulingState, week_start: str) -> str:
    """Every employee, with skills, load (shifts / weekly max) and a 7-day strip.

    Each day is one cell: the letter of the assigned shift (class `on s-<shift>`), `off` when
    the employee is unavailable for all three shifts, or empty. Rows carry `r-<employee_id>`,
    matching the `p-<employee_id>` people on the board, so app.py can link them on hover.
    """
    days = week_dates(week_start)
    by_emp: dict[str, dict[str, dict]] = {}
    for a in state.current.get(week_start, []):
        by_emp.setdefault(a["employee_id"], {})[a["date"]] = a
    head = "".join(f"<span>{DAY_LETTERS_HE[(date.fromisoformat(d).weekday() + 1) % 7]}</span>"
                   for d in days)
    rows = []
    for emp in state.dataset.employees.to_dict("records"):
        eid, cap = emp["employee_id"], int(emp["max_shifts_per_week"])
        mine = by_emp.get(eid, {})
        skills = "".join(f'<i class="dot skill-{k}" title="{escape(SKILL_NAMES_HE[k])}"></i>'
                         for k in emp["skills"].split(";"))
        cells = []
        for d in days:
            a = mine.get(d)
            if a:
                tip = " · ".join((day_label(d), SHIFT_NAMES_HE[a["shift"]],
                                  SKILL_NAMES_HE[a["skill"]]))
                cells.append(f'<b class="on s-{a["shift"]} skill-{a["skill"]}" '
                             f'title="{escape(tip)}">{SHIFT_LETTERS_HE[a["shift"]]}</b>')
            elif not any(state.is_available(eid, d, s) for s in SHIFTS):
                cells.append(f'<b class="off" title="{escape(day_label(d))} · לא זמין"></b>')
            else:
                cells.append("<b></b>")
        n = len(mine)
        load = "full" if n >= cap else "idle" if n == 0 else ""
        rows.append(
            f'<li class="r-{escape(eid)} {load}" style="--load:{n / cap:.2f}">'
            f'<span class="who">{skills}<span class="nm" title="{escape(eid)}">'
            f'{escape(emp["name"])}</span></span>'
            f'<span class="days">{"".join(cells)}</span>'
            f'<span class="load"><span class="bar"></span>{n}/{cap}</span></li>')
    working = sum(1 for e in by_emp if by_emp[e])
    return (f'<div class="roster"><div class="roster-head"><span class="ttl">עובדים</span>'
            f'<span class="cnt">{working}/{len(rows)} משובצים</span></div>'
            f'<div class="row-head"><span></span><span class="days">{head}</span><span></span>'
            f'</div><ul>{"".join(rows)}</ul></div>')


SKILL_SHORT_HE = {"forklift": "מלגזן", "picker": "מלקט", "supervisor": "אחראי"}


def employee_html(state: SchedulingState, week_start: str) -> str:
    """The weekly schedule as the course spec describes it: a row per employee, columns by day
    and shift, cells coloured by skill.

    Slot classes: `on skill-<id>` (assigned), `off` (unavailable), `changed` (assigned here,
    but not in the version before the latest solve) and `removed` (the opposite).
    """
    days = week_dates(week_start)
    slot = lambda a: (a["employee_id"], a["date"], a["shift"])  # noqa: E731
    now = {slot(a): a["skill"] for a in state.current.get(week_start, [])}
    # A first build (empty previous version) is not a "change": mark nothing.
    previous = state.previous.get(week_start) or None
    before = {slot(a): a["skill"] for a in previous} if previous else None

    day_head = "".join(f'<th class="day" scope="colgroup" colspan="{len(SHIFTS)}">'
                       f"{escape(day_label(d))}</th>" for d in days)
    shift_head = "".join(
        f'<th class="sh{" day-start" if s == SHIFTS[0] else ""}" scope="col">'
        f"{escape(SHIFT_NAMES_HE[s])}</th>" for _ in days for s in SHIFTS)
    rows = []
    for emp in state.dataset.employees.to_dict("records"):
        eid, cap = emp["employee_id"], int(emp["max_shifts_per_week"])
        dots = "".join(f'<i class="dot skill-{k}" title="{escape(SKILL_NAMES_HE[k])}"></i>'
                       for k in emp["skills"].split(";"))
        cells, n = [], 0
        for di, d in enumerate(days):
            for s in SHIFTS:
                key = (eid, d, s)
                skill, old = now.get(key), before.get(key) if before else None
                cls, text = "slot", ""
                tip = [f'{emp["name"]} ({eid})', day_label(d), SHIFT_NAMES_HE[s]]
                if s == SHIFTS[0]:
                    cls += " day-start"
                if skill:
                    n += 1
                    cls += f" on skill-{skill}"
                    text = SKILL_SHORT_HE[skill]
                    tip.append(SKILL_NAMES_HE[skill])
                    if before is not None and old != skill:
                        cls += " changed"
                        tip.append("חדש בבנייה האחרונה")
                else:
                    if not state.is_available(eid, d, s):
                        cls += " off"
                        tip.append("לא זמין")
                    if old:
                        cls += " removed"
                        text = f"<s>{SKILL_SHORT_HE[old]}</s>"
                        tip.append("הוסר בבנייה האחרונה")
                cells.append(f'<td class="{cls}" data-day="{d}" data-shift="{s}" '
                             f'style="--i:{di}" title="{escape(" · ".join(tip))}">{text}</td>')
        load = " full" if n >= cap else " idle" if n == 0 else ""
        rows.append(f'<tr class="emp e-{escape(eid)}{load}"><th class="who" scope="row" '
                    f'title="{escape(eid)}">{dots}<span class="nm">{escape(emp["name"])}</span>'
                    f'</th>{"".join(cells)}<td class="load">{n}/{cap}</td></tr>')
    return ('<table class="emp-board" aria-label="סידור שבועי לפי עובד"><colgroup>'
            f'<col class="c-who">{"<col>" * (len(days) * len(SHIFTS))}<col class="c-load">'
            f'</colgroup><thead><tr><th class="corner" rowspan="2" scope="col">עובד</th>'
            f'{day_head}<th class="corner" rowspan="2" scope="col" '
            f'title="משמרות השבוע מתוך המקסימום">סה״כ</th></tr><tr>{shift_head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def hover_css(state: SchedulingState) -> str:
    """CSS that links a roster row and the same person on the board (no JavaScript)."""
    rules = []
    for eid in state.dataset.employees["employee_id"]:
        e = escape(eid)
        rules.append(f".sched:has(.r-{e}:hover) .p-{e}, .sched:has(.p-{e}:hover) .p-{e}"
                     "{opacity:1;background:#16181B;color:#F2B544}"
                     f".sched:has(.p-{e}:hover) .r-{e}{{background:#16181B;color:#F3F1EC}}")
    return "<style>" + "".join(rules) + "</style>"


STEP_LABELS_HE = {"get_week": "קריאת סידור וזמינות", "update_availability": "עדכון זמינות",
                  "solve_schedule": "בניית סידור בפותר", "validate_schedule": "בדיקת חוקים"}


def step_summary(name: str, arguments: dict | str, result: dict) -> tuple[str, bool]:
    """One-line Hebrew label for a tool step, and whether it failed."""
    base = STEP_LABELS_HE.get(name, name)
    if "error" in result:
        return f"{base}: שגיאה", True
    if name == "solve_schedule":
        if result.get("status") == "infeasible":
            short = result.get("day_shortages") or []
            if short:
                x = short[0]
                return (f"{base}: אין פתרון חוקי ({day_label(x['date'])}: "
                        f"{x['slots']} משמרות {SKILL_NAMES_HE[x['skill']]}, "
                        f"{x['people_available']} זמינים)"), True
            return f"{base}: אין פתרון חוקי", True
        ch = result.get("changes_vs_previous", {})
        n = len(ch.get("added", [])) if isinstance(ch, dict) else 0
        return f"{base}: {result.get('assignment_count', 0)} שיבוצים, {n} חדשים", False
    if name == "validate_schedule":
        n = result.get("violation_count", 0)
        return (f"{base}: תקין" if n == 0 else f"{base}: {n} הפרות"), n > 0
    if name == "update_availability" and isinstance(arguments, dict):
        who = arguments.get("employee", "")
        return f"{base}: {who} {arguments.get('date', '')}", False
    return base, False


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
