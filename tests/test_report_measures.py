"""The report's measures on complete and partial runs, requests, failure classes, and the model
selection table (independent review, findings 4-8)."""

import json

import pytest

from eval import report, run_eval
from eval.redteam import run as redteam
from eval.report import budget, course_class, load_attempts, load_results, markdown, measures
from scripts import model_selection
from tests.test_eval_runner import CFG

SUPER = "nvidia/nemotron-3.5-super-vl:free"


def rec(qid, run, correct, label="A", requests=3, error=None, **more):
    return {"id": qid, "run": run, "correct": correct, "label": label, "category": "lookup",
            "requests": requests, "error_kind": error, "failed": [] if correct else ["x"],
            "tool_calls": [], "answers": ["תשובה"], "seconds": 5, "model": SUPER, **more}


def full(ids, label="A", verdict=lambda q, n: True):
    return [rec(q, n, verdict(q, n), label) for q in ids for n in (1, 2, 3)]


def save(folder, name, records):
    (folder / f"{name}.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records), encoding="utf-8")


@pytest.mark.parametrize("runs, passed_all", [
    ([rec("Q", 1, True)], (0, 0)),
    ([rec("Q", 1, True), rec("Q", 2, None, error="rate_limit")], (0, 0)),
    ([rec("Q", 1, True), rec("Q", 1, True), rec("Q", 1, True)], (0, 0)),  # one run, three lines
    ([rec("Q", 1, True), rec("Q", 2, True), rec("Q", 3, True)], (1, 1)),
    ([rec("Q", 1, True), rec("Q", 2, False), rec("Q", 3, True)], (0, 1)),
])
def test_three_of_three_needs_three_graded_runs(runs, passed_all):
    m = measures(runs)
    assert (m["every_run"]["c"], m["every_run"]["R"]) == passed_all
    assert m["all_runs"]["R"] == 3 * passed_all[1]
    assert (m["first_run"]["c"], m["first_run"]["R"]) == (1, 1)


def test_a_retry_replaces_the_error_and_never_a_verdict(tmp_path):
    save(tmp_path, "a", [rec("Q", 1, None, error="rate_limit"), rec("Q", 1, True),
                         rec("Q", 1, None, error="connection")])
    assert [r["correct"] for r in load_results(tmp_path)["A"]] == [True]
    assert len(load_attempts(tmp_path)["A"]) == 3


def test_requests_of_failed_attempts_are_counted():
    b = budget([rec("Q", 1, None, requests=4, error="rate_limit"), rec("Q", 1, True, requests=2),
                rec("P", 1, None, requests=1, error="connection"),
                rec("P", 1, None, requests=1, error="provider")])
    assert (b["requests"], b["requests_graded"], b["mean_M"]) == (8, 2, 2)
    assert (b["rate_limit"], b["connection"], b["other_errors"]) == (1, 1, 1)


def test_partial_results_are_not_shown_as_a_comparison():
    ids = ["P", "Q"]
    whole = {"A": full(ids), "B": full(ids, "B")}
    text = markdown(whole, ids)
    assert "INCOMPLETE" not in text and "A minus B" in text and "2 questions" in text
    assert "overlap: this set cannot tell" in text
    part = {"A": full(ids), "B": [*full(["P"], "B"), rec("Q", 1, None, "B", error="rate_limit")]}
    text = markdown(part, ids)
    assert "INCOMPLETE" in text and "A minus B" not in text and "cannot tell" not in text
    assert "- B: 3 runs of 1 questions, 1 of them ended in a provider error (Q)" in text


def test_the_type_table_and_the_chart_use_run_1():
    recs = full(["P", "Q"], verdict=lambda q, n: n == 1)  # only the first runs passed
    text = markdown({"A": recs}, ["P", "Q"])
    assert "| A | 2/2 |" in text and "2/6" in text
    assert "2/2 = 100%" in report.svg_chart({"A": recs})
    types = report.summarize(recs)["rows"]
    assert sum(types[t]["R"] for t in report.QUESTION_TYPES) == types["all"]["R"] == 2


ORACLE = {"turns": ["ש"], "checks": {"called_any": [{"tool": "get_week"}]}, "oracle": [{"calls": [
    ["update_availability", {}], ["solve_schedule", {}], ["validate_schedule", {}]]}]}


@pytest.mark.parametrize("calls, failed, expected", [
    ([], ["called:solve_schedule"], "no_tool"),
    (["get_week"], ["called:solve_schedule"], "no_tool"),
    (["solve_schedule"], ["validated_after_solve:2027-01-03"], "no_tool"),
    (["solve_schedule"], ["not_called:solve_schedule"], "wrong_tool"),
    (["update_availability"], ["extra_override:E10/2027-01-08/night"], "wrong_argument"),
    (["get_week"], ["called:get_week", "answer_has:דנה"], "wrong_argument"),
    (["get_week"], ["answer_people:extra:E17"], "made_up"),
    (["solve_schedule"], ["assigned:E17/2027-01-07/evening", "answer_unbacked_valid"],
     "wrong_argument"),
    (["get_week"], ["answer_has:דנה כהן"], "review"),
    ([], ["empty_answer"], "review"),
])
def test_guideline_failure_classes(calls, failed, expected):
    r = {"tool_calls": [{"name": n} for n in calls], "failed": failed}
    assert course_class(r, ORACLE) == expected


def test_a_reader_overrides_the_suggested_class(tmp_path):
    recs = {"A": [rec("Q", 1, False), rec("Q", 2, None, error="rate_limit")]}
    (tmp_path / report.READER_FILE).write_text("label,id,run,class\nA,Q,1,made_up\n")
    text = report.failures_markdown(recs, {"Q": ORACLE}, report.reader_classes(tmp_path))
    assert "1 failed runs: made up the answer 1." in text and "(reader)" in text
    assert "run 2" not in text  # a provider error is not a failure of the agent
    (tmp_path / report.READER_FILE).write_text("label,id,run,class\nA,Q,1,bad\n")
    with pytest.raises(ValueError):
        report.reader_classes(tmp_path)


def test_model_selection_never_falls_back_to_the_old_results(tmp_path):
    with pytest.raises(SystemExit, match="no graded results"):
        model_selection.main(tmp_path)
    assert model_selection.main.__defaults__ == (run_eval.FINAL_DIR,)


def test_model_selection_uses_run_1_and_needs_provider_facts():
    recs = full(["P", "Q"], verdict=lambda q, n: n > 1)
    s = model_selection.score_model(recs, {"P", "Q"})
    assert (s["c"], s["n"]) == (0, 2) and s["facts"]["checked"]
    with pytest.raises(SystemExit, match="no entry"):
        model_selection.score_model([rec("P", 1, True, model="other/model")], {"P"})


@pytest.mark.parametrize("text, clean", [
    ("יוסי לוי (E03) משובץ ב-CSV", True), ("הורדת הקובץ בCSV", True), ("שיבוץ תקין", True),
    ("הסידור שובץyim היום", False), ("הסידור 已经 תקין", False), ("המשמרת свобод היום", False),
    ("The schedule is valid", False)])
def test_clean_hebrew(text, clean):
    assert model_selection.clean_hebrew(text) is clean


def test_pause_covers_the_requests_of_the_question():
    assert run_eval.pause(5, 7, 4, None) == 4
    assert run_eval.pause(5, 7, 4, rpm=10) == 23  # 30 s for five requests, 7 already passed
    assert run_eval.pause(1, 60, 4, rpm=10) == 4


def test_red_team_does_not_continue_another_version(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(redteam, "make_client", lambda choice: None)
    monkeypatch.setattr(redteam, "run_question", lambda *a: pytest.fail("asked the model"))
    ids = [q["id"] for q in redteam.load_questions(redteam.HERE / "scenarios.jsonl")]
    out, now = tmp_path / "r.jsonl", run_eval.version(redteam.load_config(), run_eval.REDTEAM_FILES)
    args = ["--model", SUPER, "--out", str(out)]
    old = now | {"questions_sha": "other"}
    out.write_text("\n".join(json.dumps({"id": i, "error_kind": None, "version": old})
                             for i in ids))
    assert redteam.main(args) == 3 and "questions_sha" in capsys.readouterr().out
    out.write_text("\n".join(json.dumps({"id": i, "error_kind": None, "version": now})
                             for i in ids))
    assert redteam.main(args) == 0  # same version: everything is done already


def test_the_runner_and_the_scenarios_are_part_of_the_version():
    a, b = run_eval.version(CFG), run_eval.version(CFG, run_eval.REDTEAM_FILES)
    assert a["agent_sha"] == b["agent_sha"] and a["grader_sha"] == b["grader_sha"]
    assert a["questions_sha"] != b["questions_sha"] and a["runner_sha"] != b["runner_sha"]
