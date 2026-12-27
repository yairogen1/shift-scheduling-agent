"""An approved schedule is where the next session starts (tests/CASES.md A1-A8).

Every test writes to pytest's tmp_path, never to the real data/runtime/.
"""

import json

from tools.availability import update_availability
from tools.solver import solve_schedule
from tools.state import SchedulingState

W1, W2 = "2027-01-03", "2027-01-10"
WED, THU = "2027-01-06", "2027-01-07"


def approved_after_call_off(runtime, eid="E19", day=WED):
    s = SchedulingState.fresh()
    s.today = day
    update_availability(s, eid, day, False, shift="morning")
    assert solve_schedule(s, W1)["status"] == "ok"
    return s, s.save_confirmed(W1, out_dir=runtime)


def test_a1_nothing_approved_is_the_baseline(tmp_path):
    base = SchedulingState.fresh()
    for runtime in (tmp_path / "missing", tmp_path):
        s = SchedulingState.resume(runtime_dir=runtime)
        assert s.current == base.current and s.overrides == {} and s.loaded == {}


def test_a2_resume_starts_from_the_approved_schedule(tmp_path):
    approved, path = approved_after_call_off(tmp_path)
    s = SchedulingState.resume(runtime_dir=tmp_path)
    assert s.current[W1] == approved.current[W1] != SchedulingState.fresh().current[W1]
    assert s.overrides == {("E19", WED, "morning"): False}
    assert s.loaded == {W1: path}


def test_a3_the_latest_approval_wins(tmp_path):
    approved_after_call_off(tmp_path, "E19", WED)
    later, path = approved_after_call_off(tmp_path, "E16", THU)
    s = SchedulingState.resume(runtime_dir=tmp_path)
    assert s.current[W1] == later.current[W1]
    assert s.overrides == {("E16", THU, "morning"): False}
    assert s.loaded[W1] == path


def test_a4_other_weeks_stay_published(tmp_path):
    approved_after_call_off(tmp_path)
    s = SchedulingState.resume(runtime_dir=tmp_path)
    assert s.current.get(W2) == SchedulingState.fresh().current.get(W2)  # none published yet
    assert list(s.loaded) == [W1]


def test_a5_only_overrides_inside_the_approved_week(tmp_path):
    s = SchedulingState.fresh()
    update_availability(s, "E19", WED, False, shift="morning")
    update_availability(s, "E05", "2027-01-12", False)  # week 2, not approved
    solve_schedule(s, W1)
    s.save_confirmed(W1, out_dir=tmp_path)
    assert SchedulingState.resume(runtime_dir=tmp_path).overrides == {
        ("E19", WED, "morning"): False}


def test_a6_bad_files_are_skipped(tmp_path):
    (tmp_path / f"schedule_{W1}_20270101-000000-000000.json").write_text("{not json")
    (tmp_path / "schedule_2030-01-06_20270101-000000-000000.json").write_text(
        json.dumps({"week_start": "2030-01-06", "assignments": [],
                    "availability_overrides": []}))
    s = SchedulingState.resume(runtime_dir=tmp_path)
    assert s.current == SchedulingState.fresh().current
    assert len(s.skipped) == 2 and all("reason" in k for k in s.skipped)
    _, path = approved_after_call_off(tmp_path)  # a newer good file still loads
    assert SchedulingState.resume(runtime_dir=tmp_path).loaded == {W1: path}


def test_a7_approving_again_keeps_the_first_approval(tmp_path):
    approved_after_call_off(tmp_path, "E19", WED)
    s = SchedulingState.resume(runtime_dir=tmp_path)
    s.today = WED
    update_availability(s, "E16", THU, False, shift="morning")
    assert solve_schedule(s, W1)["status"] == "ok"
    s.save_confirmed(W1, out_dir=tmp_path)
    again = SchedulingState.resume(runtime_dir=tmp_path)
    assert again.overrides == {("E19", WED, "morning"): False, ("E16", THU, "morning"): False}
    assert again.current[W1] == s.current[W1]


def test_a8_two_approvals_in_one_second_are_two_files(tmp_path):
    s = SchedulingState.fresh()
    a, b = s.save_confirmed(W1, out_dir=tmp_path), s.save_confirmed(W1, out_dir=tmp_path)
    assert a != b and len(list(tmp_path.glob("schedule_*.json"))) == 2
