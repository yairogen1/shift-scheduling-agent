"""UI table helpers: grid shape, change highlighting, CSV export, violation text."""

import io

import pandas as pd

from tools.availability import update_availability
from tools.solver import solve_schedule
from tools.state import SchedulingState
from ui.schedule_view import (
    schedule_csv,
    schedule_grid,
    schedule_html,
    step_summary,
    violation_text,
)

WEEK = "2027-01-03"


def test_grid_shape_and_no_changes_before_solve():
    state = SchedulingState.fresh()
    names, changed = schedule_grid(state, WEEK)
    assert names.shape == (9, 7)  # 3 shifts x 3 skills, 7 days
    assert not changed.to_numpy().any()
    html, n_changed = schedule_html(state, WEEK)
    assert n_changed == 0 and html.count("<td") == 63 and "changed" not in html


def test_changes_are_marked_after_solve():
    state = SchedulingState.fresh()
    worked = state.current[WEEK][0]
    update_availability(state, worked["employee_id"], worked["date"], False, worked["shift"])
    assert solve_schedule(state, WEEK)["status"] == "ok"
    _, changed = schedule_grid(state, WEEK)
    assert changed.to_numpy().any()
    html, n_changed = schedule_html(state, WEEK)
    assert n_changed == changed.to_numpy().sum() == html.count(" changed\"")


def test_csv_has_every_assignment_and_hebrew():
    state = SchedulingState.fresh()
    raw = schedule_csv(state, WEEK)
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM for Excel
    df = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
    assert len(df) == len(state.current[WEEK])
    assert {"date", "shift_he", "skill_he", "employee_id", "name"} <= set(df.columns)


def test_violation_text_is_hebrew():
    state = SchedulingState.fresh()
    line = violation_text(state, {"rule": "rest_after_night", "employee_id": "E01",
                                  "date": "2027-01-05", "detail": "x"})
    assert "בוקר מיד אחרי לילה" in line and "דנה כהן" in line


def test_first_build_of_a_week_marks_nothing():
    state = SchedulingState.fresh()
    week2 = state.dataset.weeks[1]
    assert not state.current.get(week2)  # no published baseline for week 2
    assert solve_schedule(state, week2)["status"] == "ok"
    _, changed = schedule_grid(state, week2)
    assert not changed.to_numpy().any()


def test_board_escapes_html_in_names():
    state = SchedulingState.fresh()
    state.dataset.employees.loc[0, "name"] = "<b>x</b>"
    html, _ = schedule_html(state, WEEK)
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html


def test_step_summary_flags_failures():
    ok = step_summary("validate_schedule", {}, {"violation_count": 0})
    assert ok == ("בדיקת חוקים: תקין", False)
    assert step_summary("solve_schedule", {}, {"status": "infeasible"})[1] is True
    assert step_summary("get_week", {}, {"error": "bad"})[1] is True


def test_roster_lists_everyone_with_load_and_days():
    from ui.schedule_view import hover_css, roster_html

    state = SchedulingState.fresh()
    html = roster_html(state, WEEK)
    assert html.count("<li ") == 22
    per_emp = {}
    for a in state.current[WEEK]:
        per_emp[a["employee_id"]] = per_emp.get(a["employee_id"], 0) + 1
    assert html.count('class="on ') == sum(per_emp.values()) == 94
    e01 = html.split('class="r-E01')[1].split("</li>")[0]
    assert e01.endswith(f"{per_emp['E01']}/5</span>")
    # E19 never works Fridays: 8/1 is greyed out as unavailable, not left empty
    e19 = html.split('class="r-E19')[1].split("</li>")[0]
    assert 'class="off" title="שישי 8/1' in e19
    css = hover_css(state)
    assert ".r-E01:hover" in css and ".p-E22:hover" in css


def test_board_people_carry_ids_for_hover_link():
    state = SchedulingState.fresh()
    html, _ = schedule_html(state, WEEK)
    assert html.count('class="person p-E') == 94


def test_roster_day_letters_are_alef_to_shin():
    import re

    from ui.schedule_view import roster_html

    html = roster_html(SchedulingState.fresh(), WEEK)
    head = re.search(r'class="row-head">.*?</div>', html).group(0)
    assert re.findall(r"<span>([^<]+)</span>", head) == ["א׳", "ב׳", "ג׳", "ד׳", "ה׳", "ו׳", "ש׳"]


def _employee_cells(html):
    """{(employee, date, shift): css classes} of every slot cell in the per-employee table."""
    import re

    out = {}
    for row in re.findall(r'<tr class="emp e-.*?</tr>', html, re.S):
        eid = re.match(r'<tr class="emp e-(E\d+)', row).group(1)
        for cls, day, shift in re.findall(
                r'<td class="slot([^"]*)" data-day="([^"]+)" data-shift="([^"]+)"', row):
            out[eid, day, shift] = set(cls.split())
    return out


def test_employee_table_has_a_row_per_employee_and_a_column_per_day_and_shift():
    from ui.schedule_view import employee_html

    state = SchedulingState.fresh()
    cells = _employee_cells(employee_html(state, WEEK))
    assert len(cells) == 22 * 7 * 3
    # exactly the published assignments are filled, each with the class of its own skill
    filled = {k: next(c for c in v if c.startswith("skill-")) for k, v in cells.items()
              if "on" in v}
    assert filled == {(a["employee_id"], a["date"], a["shift"]): f"skill-{a['skill']}"
                      for a in state.current[WEEK]}
    assert not any(v & {"changed", "removed"} for v in cells.values())


def test_employee_table_marks_unavailable_shifts():
    from ui.schedule_view import employee_html

    state = SchedulingState.fresh()
    cells = _employee_cells(employee_html(state, WEEK))
    for (eid, day, shift), cls in cells.items():
        if "on" not in cls:
            assert ("off" in cls) == (not state.is_available(eid, day, shift))


def test_employee_table_marks_added_and_removed_shifts_after_a_solve():
    from ui.schedule_view import employee_html

    state = SchedulingState.fresh()
    gone = state.current[WEEK][0]
    before = {(a["employee_id"], a["date"], a["shift"], a["skill"]) for a in state.current[WEEK]}
    update_availability(state, gone["employee_id"], gone["date"], False, gone["shift"])
    assert solve_schedule(state, WEEK)["status"] == "ok"
    now = {(a["employee_id"], a["date"], a["shift"], a["skill"]) for a in state.current[WEEK]}
    cells = _employee_cells(employee_html(state, WEEK))
    filled_now = {k[:3] for k in now}
    assert {k for k, v in cells.items() if "changed" in v} == {k[:3] for k in now - before}
    assert ({k for k, v in cells.items() if "removed" in v}
            == {k[:3] for k in before - now} - filled_now)
    assert "removed" in cells[gone["employee_id"], gone["date"], gone["shift"]]


def test_employee_table_first_build_empty_week_and_escaping():
    from ui.schedule_view import employee_html

    state = SchedulingState.fresh()
    week2 = state.dataset.weeks[1]
    empty = _employee_cells(employee_html(state, week2))
    assert len(empty) == 22 * 7 * 3 and not any("on" in v for v in empty.values())
    assert solve_schedule(state, week2)["status"] == "ok"
    built = _employee_cells(employee_html(state, week2))
    assert any("on" in v for v in built.values())
    assert not any(v & {"changed", "removed"} for v in built.values())  # a first build is no change
    state.dataset.employees.loc[0, "name"] = "<b>x</b>"
    assert "<b>x</b>" not in employee_html(state, WEEK)
