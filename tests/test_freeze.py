"""Mid-week changes: what already happened must not change (tests/CASES.md F1-F27).

F1-F11 freeze by day (`freeze_before` / `state.today`), F12-F27 by shift (`state.now_shift`).

Red stage: EMPTY_IMPL=tools.solver:solve_schedule pytest tests/test_freeze.py
"""

import pytest

from agent.config import load_config
from agent.prompt import build_system_prompt
from eval.grading import grade
from sim.run_week import changed_count, past_changed
from tools.availability import update_availability
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import check_schedule, is_past

WEEK = "2027-01-03"
DAYS = [f"2027-01-0{d}" for d in range(3, 10)]  # Sunday..Saturday
SUN, MON, TUE, WED, THU, FRI, SAT = DAYS


@pytest.fixture
def state():
    return SchedulingState.fresh()


def on(assignments, *days):
    return sorted((a["date"], a["shift"], a["skill"], a["employee_id"])
                  for a in assignments if a["date"] in days)


def wednesday_forklift(state):
    return next(a["employee_id"] for a in state.current[WEEK]
                if a["date"] == WED and a["skill"] == "forklift" and a["shift"] == "morning")


def objective(result):
    changes = result["changes_vs_previous"]
    return len(changes["added"]) + len(changes["removed"]), result["night_shift_spread"]


def put_in_current(state, eid, day, shift, skill="picker"):
    state.overrides[(eid, day, shift)] = True
    state.current[WEEK] = [a for a in state.current[WEEK]
                           if not (a["employee_id"] == eid and a["date"] == day)]
    state.current[WEEK].append({"employee_id": eid, "date": day, "shift": shift, "skill": skill})


def test_f1_absence_on_wednesday_keeps_sunday_to_tuesday(state):
    before = on(state.current[WEEK], SUN, MON, TUE)
    update_availability(state, wednesday_forklift(state), WED, False)
    result = solve_schedule(state, WEEK, freeze_before=WED)
    assert result["status"] == "ok"
    assert result["frozen_days"] == [SUN, MON, TUE]
    assert on(state.current[WEEK], SUN, MON, TUE) == before


def test_f2_no_change_is_dated_before_the_freeze(state):
    update_availability(state, wednesday_forklift(state), WED, False)
    changes = solve_schedule(state, WEEK, freeze_before=WED)["changes_vs_previous"]
    assert changes["removed"], "the absent worker must be removed"
    assert all(c["date"] >= WED for c in changes["added"] + changes["removed"])


def test_f3_freeze_on_the_first_day_is_no_freeze():
    a, b = SchedulingState.fresh(), SchedulingState.fresh()
    for s in (a, b):
        update_availability(s, wednesday_forklift(s), WED, False)
    ra = solve_schedule(a, WEEK)
    rb = solve_schedule(b, WEEK, freeze_before=SUN)
    assert rb["frozen_days"] == []
    # Two optima can tie (e.g. E13 or E17 on Wednesday morning) and 8 CP-SAT workers may return
    # either one, so compare what is unique: the objective terms, not the assignments.
    assert objective(ra) == objective(rb)


def test_f4_freeze_on_saturday_only_saturday_can_change(state):
    before = on(state.current[WEEK], *DAYS[:6])
    result = solve_schedule(state, WEEK, freeze_before=SAT)
    assert result["status"] == "ok"
    assert on(state.current[WEEK], *DAYS[:6]) == before


def test_f5_freeze_after_the_week_leaves_nothing_to_plan(state):
    result = solve_schedule(state, WEEK, freeze_before="2027-01-10")
    assert "nothing left to plan" in result["error"]


def test_f6_freeze_date_not_iso(state):
    assert "freeze_before" in solve_schedule(state, WEEK, freeze_before="Wednesday")["error"]


def test_f7_pin_on_a_frozen_day(state):
    pins = [{"employee_id": "E01", "date": MON, "shift": "morning"}]
    assert "frozen" in solve_schedule(state, WEEK, pins=pins, freeze_before=WED)["error"]


def test_f8_frozen_shifts_count_toward_the_weekly_maximum(state):
    for day in (SUN, MON, TUE, WED, THU):  # E01 (max 5) already worked 5 days
        put_in_current(state, "E01", day, "morning")
    state.overrides[("E01", FRI, "evening")] = True
    pins = [{"employee_id": "E01", "date": FRI, "shift": "evening"}]
    assert solve_schedule(state, WEEK, pins=pins, freeze_before=FRI)["status"] == "infeasible"


def test_f9_frozen_night_blocks_the_next_morning(state):
    put_in_current(state, "E01", TUE, "night")
    state.overrides[("E01", WED, "morning")] = True
    pins = [{"employee_id": "E01", "date": WED, "shift": "morning"}]
    assert solve_schedule(state, WEEK, pins=pins, freeze_before=WED)["status"] == "infeasible"


def test_f10_state_today_is_the_default_freeze(state):
    state.today = WED
    before = on(state.current[WEEK], SUN, MON, TUE)
    update_availability(state, wednesday_forklift(state), WED, False)
    result = solve_schedule(state, WEEK)
    assert result["frozen_days"] == [SUN, MON, TUE]
    assert on(state.current[WEEK], SUN, MON, TUE) == before


def test_f11_unavailability_reported_for_a_past_day_keeps_history(state):
    worked_monday = next(a for a in state.current[WEEK] if a["date"] == MON)
    update_availability(state, worked_monday["employee_id"], MON, False)
    result = solve_schedule(state, WEEK, freeze_before=WED)
    assert result["status"] == "ok"
    assert worked_monday in state.current[WEEK]
    open_days = [v for v in check_schedule(state, WEEK, state.current[WEEK])
                 if v.get("date", WED) >= WED]
    assert open_days == []


# ---- freeze by shift: the schedule was approved, a worker calls off just before a shift ----

def at_wednesday_evening(state):
    state.today, state.now_shift = WED, "evening"
    return state


def slot(assignments, day, shift):
    return sorted((a["skill"], a["employee_id"]) for a in assignments
                  if a["date"] == day and a["shift"] == shift)


def evening_worker(state):
    return next(a["employee_id"] for a in state.current[WEEK]
                if a["date"] == WED and a["shift"] == "evening" and a["skill"] == "forklift")


def test_f12_call_off_before_the_evening_keeps_the_morning(state):
    at_wednesday_evening(state)
    past = on(state.current[WEEK], SUN, MON, TUE)
    morning = slot(state.current[WEEK], WED, "morning")
    eid = evening_worker(state)
    update_availability(state, eid, WED, False, shift="evening")
    result = solve_schedule(state, WEEK)
    assert result["status"] == "ok"
    assert result["frozen_days"] == [SUN, MON, TUE]
    assert result["frozen_shifts"] == [{"date": WED, "shift": "morning"}]
    assert on(state.current[WEEK], SUN, MON, TUE) == past
    assert slot(state.current[WEEK], WED, "morning") == morning
    assert not any(a["employee_id"] == eid and a["date"] == WED and a["shift"] == "evening"
                   for a in state.current[WEEK])


def test_f13_no_change_before_the_cut(state):
    at_wednesday_evening(state)
    update_availability(state, evening_worker(state), WED, False, shift="evening")
    changes = solve_schedule(state, WEEK)["changes_vs_previous"]
    assert changes["removed"], "the worker who called off must be removed"
    for c in changes["added"] + changes["removed"]:
        assert c["date"] >= WED and (c["date"], c["shift"]) != (WED, "morning")


def test_f14_one_shift_per_day_across_the_cut(state):
    at_wednesday_evening(state)
    put_in_current(state, "E01", WED, "morning")
    state.overrides[("E01", WED, "evening")] = True
    pins = [{"employee_id": "E01", "date": WED, "shift": "evening"}]
    assert solve_schedule(state, WEEK, pins=pins)["status"] == "infeasible"


def test_f15_frozen_shifts_of_today_count_toward_the_weekly_maximum(state):
    for day in (SUN, MON, TUE, WED):  # E01 (max 5)
        put_in_current(state, "E01", day, "morning")
    for day in (THU, FRI):
        state.overrides[("E01", day, "evening")] = True
    pins = [{"employee_id": "E01", "date": d, "shift": "evening"} for d in (THU, FRI)]
    state.today, state.now_shift = WED, "morning"  # Wednesday morning still open: 3 + 2
    assert solve_schedule(state, WEEK, pins=pins)["status"] == "ok"
    fresh = SchedulingState.fresh()
    for day in (SUN, MON, TUE, WED):
        put_in_current(fresh, "E01", day, "morning")
    for day in (THU, FRI):
        fresh.overrides[("E01", day, "evening")] = True
    at_wednesday_evening(fresh)  # Wednesday morning already happened: 4 + 2 > 5
    assert solve_schedule(fresh, WEEK, pins=pins)["status"] == "infeasible"


def test_f16_rest_rule_after_the_cut(state):
    state.today, state.now_shift = WED, "night"
    state.overrides[("E01", WED, "night")] = True
    state.overrides[("E01", THU, "morning")] = True
    pins = [{"employee_id": "E01", "date": WED, "shift": "night"},
            {"employee_id": "E01", "date": THU, "shift": "morning"}]
    assert solve_schedule(state, WEEK, pins=pins)["status"] == "infeasible"


def test_f17_now_shift_morning_is_the_day_freeze():
    a, b = SchedulingState.fresh(), SchedulingState.fresh()
    for s in (a, b):
        update_availability(s, wednesday_forklift(s), WED, False)
    ra = solve_schedule(a, WEEK, freeze_before=WED)
    b.today, b.now_shift = WED, "morning"
    rb = solve_schedule(b, WEEK)
    assert rb["frozen_days"] == [SUN, MON, TUE] and rb["frozen_shifts"] == []
    assert objective(ra) == objective(rb)


def test_f18_now_shift_night_keeps_morning_and_evening(state):
    state.today, state.now_shift = WED, "night"
    kept = {sh: slot(state.current[WEEK], WED, sh) for sh in ("morning", "evening")}
    night = next(a["employee_id"] for a in state.current[WEEK]
                 if a["date"] == WED and a["shift"] == "night" and a["skill"] == "picker")
    update_availability(state, night, WED, False, shift="night")
    result = solve_schedule(state, WEEK)
    assert result["status"] == "ok"
    assert result["frozen_shifts"] == [{"date": WED, "shift": "morning"},
                                       {"date": WED, "shift": "evening"}]
    assert {sh: slot(state.current[WEEK], WED, sh) for sh in kept} == kept


def test_f19_now_shift_not_a_shift(state):
    state.today, state.now_shift = WED, "noon"
    assert "now_shift" in solve_schedule(state, WEEK)["error"]


def test_f20_pin_on_a_shift_that_already_started(state):
    at_wednesday_evening(state)
    pins = [{"employee_id": "E01", "date": WED, "shift": "morning"}]
    assert "frozen" in solve_schedule(state, WEEK, pins=pins)["error"]


def test_f21_call_off_reported_after_the_morning_keeps_it(state):
    at_wednesday_evening(state)
    worked = next(a for a in state.current[WEEK] if a["date"] == WED and a["shift"] == "morning")
    update_availability(state, worked["employee_id"], WED, False, shift="morning")
    result = solve_schedule(state, WEEK)
    assert result["status"] == "ok"
    assert worked in state.current[WEEK]
    live = [v for v in check_schedule(state, WEEK, state.current[WEEK])
            if not is_past(v, WED, "evening")]
    assert live == []


def test_f22_now_shift_without_today_is_no_freeze(state):
    state.now_shift = "evening"
    result = solve_schedule(state, WEEK)
    assert result["frozen_days"] == [] and result["frozen_shifts"] == []


def test_f23_is_past():
    def v(day, shift=None, rule="coverage"):
        return {"rule": rule, "date": day, **({"shift": shift} if shift else {})}
    assert is_past(v(TUE, "night"), WED, None)
    assert not is_past(v(WED, "morning"), WED, None)
    assert not is_past(v(WED, "morning"), WED, "morning")
    assert is_past(v(WED, "morning"), WED, "evening")
    assert is_past(v(WED, "evening"), WED, "night")
    assert not is_past(v(WED, "night"), WED, "night")
    assert is_past(v(WED, rule="rest_after_night"), WED, "evening")  # dated by its morning
    assert not is_past(v(WED, rule="one_shift_per_day"), WED, "night")  # a whole-day rule
    assert not is_past({"rule": "max_shifts_per_week", "employee_id": "E01"}, WED, "night")
    assert not is_past(v(TUE, "night"), None, "evening")


def test_f24_no_one_who_already_worked_today_fills_the_night():
    # Wednesday night's forklift operator calls off before the night. Every other forklift
    # operator is unavailable or already worked Wednesday morning or evening.
    def run(now_shift):
        s = SchedulingState.fresh()
        s.today, s.now_shift = WED, now_shift
        update_availability(s, "E03", WED, False, shift="night")
        return s, solve_schedule(s, WEEK)
    _, by_day = run("morning")  # the day freeze "fixes" it by rewriting a shift that happened
    assert by_day["status"] == "ok"
    _, by_shift = run("night")
    assert by_shift["status"] == "infeasible"
    gap = by_shift["uncovered"]
    assert [(u["date"], u["shift"], u["skill"], u["missing"]) for u in gap] == [
        (WED, "night", "forklift", 1)]
    reasons = {c["employee_id"]: c["reason"] for c in gap[0]["candidates_not_used"]}
    assert reasons["E01"] == "already works another shift that day"


def test_f25_prompt_says_which_shift_is_next():
    weeks = ["2027-01-03", "2027-01-10"]
    evening = build_system_prompt(WED, weeks, "evening")
    assert "just before the evening shift" in evening and "frozen_shifts" in evening
    assert build_system_prompt(WED, weeks, "morning") == build_system_prompt(WED, weeks)
    assert "just before" not in build_system_prompt(WED, weeks)


def test_f26_config_now_shift(tmp_path):
    text = load_config.__defaults__[0].read_text(encoding="utf-8")
    without = "\n".join(line for line in text.splitlines() if not line.startswith("now_shift"))
    path = tmp_path / "without.toml"
    path.write_text(without, encoding="utf-8")
    assert load_config(path).now_shift is None
    path = tmp_path / "with.toml"
    path.write_text(without.replace('today = "', 'now_shift = "evening"\ntoday = "', 1),
                    encoding="utf-8")
    assert load_config(path).now_shift == "evening"
    assert load_config().now_shift == "morning"  # the app's config.toml


def test_f27_sim_and_grader_agree_on_the_cut(state):
    before = list(state.current[WEEK])
    morning = next(a for a in before if a["date"] == WED and a["shift"] == "morning")
    evening = next(a for a in before if a["date"] == WED and a["shift"] == "evening")
    moved_morning = [a for a in before if a is not morning] + [{**morning, "employee_id": "E99"}]
    moved_evening = [a for a in before if a is not evening] + [{**evening, "employee_id": "E99"}]
    assert past_changed(before, moved_morning, WED, "evening") == 2
    assert past_changed(before, moved_evening, WED, "evening") == 0
    assert changed_count(before, moved_evening, WED, "evening") == 1
    assert past_changed(before, moved_morning, WED) == 0  # day cut: Wednesday is open

    question = {"id": "X", "today": WED, "now_shift": "evening",
                "checks": {"past_unchanged": True}}
    state.current[WEEK] = moved_morning
    assert grade(question, state, [], "done")[1] == ["past_unchanged"]
    state.current[WEEK] = moved_evening
    assert grade(question, state, [], "done")[0]
