"""Saved results: what each line holds, no mixing of versions, and the three measures."""

import json

import pytest

from eval import recheck, run_eval
from eval.report import bootstrap, difference, measures, question_scores
from tests.test_agent_loop import FakeClient, _completion
from tests.test_eval_runner import CFG, CHOICE, Q


def made(answer="המלגזן הוא יוסי לוי (E03)."):
    client = FakeClient([_completion(tool_calls=[("get_week", {
        "week_start": "2027-01-03", "date": "2027-01-07", "shift": "night"})]),
        _completion(answer)])
    raw = run_eval.run_question(client, CHOICE, CFG, Q["L02"])
    return run_eval.to_record(Q["L02"], 1, CHOICE, raw,
                              {"version": run_eval.version(CFG), "commit": run_eval.commit()})


def test_a_record_keeps_tool_results_state_and_version():
    rec = json.loads(json.dumps(made(), ensure_ascii=False))
    assert rec["correct"] is True
    names = [a["name"] for s in rec["tool_calls"][0]["result"]["slots"] for a in s["assigned"]]
    assert "יוסי לוי" in names
    assert rec["final_state"]["schedule"]["2027-01-03"]
    assert set(rec["version"]) == {"agent_sha", "questions_sha", "grader_sha", "runner_sha",
                                   "settings"}
    assert recheck.regrade(rec) == (True, [])  # graded again from the record alone


def run_main(tmp_path, monkeypatch, replies):
    monkeypatch.setattr(run_eval, "make_client", lambda choice: FakeClient(replies))
    return run_eval.main(["--model", CHOICE.label, "--ids", "R09", "--sleep", "0",
                          "--out-dir", str(tmp_path)])


def test_continuing_the_same_version_skips_what_is_done(tmp_path, monkeypatch):
    assert run_main(tmp_path, monkeypatch, [_completion("לא הבנתי את הבקשה.")]) == 0
    assert run_main(tmp_path, monkeypatch, []) == 0  # nothing left to ask the model
    path, = tmp_path.glob("*.jsonl")
    assert len(path.read_text().splitlines()) == 1


@pytest.mark.parametrize("version", [None, "changed"])
def test_another_version_is_never_continued(tmp_path, monkeypatch, version):
    assert run_main(tmp_path, monkeypatch, [_completion("לא הבנתי את הבקשה.")]) == 0
    path, = tmp_path.glob("*.jsonl")
    rec = json.loads(path.read_text())
    if version is None:
        del rec["version"]
    else:
        rec["version"]["agent_sha"] = version
    path.write_text(json.dumps(rec) + "\n")
    before = path.read_text()
    assert run_main(tmp_path, monkeypatch, []) == 3
    assert path.read_text() == before


def test_the_default_folder_is_not_the_old_results():
    old = {p.name for p in run_eval.RESULTS_DIR.glob("*.jsonl")}
    assert old and run_eval.FINAL_DIR != run_eval.RESULTS_DIR


def records(table):
    return [{"id": q, "run": i + 1, "correct": ok, "requests": 1}
            for q, runs in table.items() for i, ok in enumerate(runs)]


def test_three_measures():
    recs = records({"a": [True, True, True], "b": [True, False, True],
                    "c": [False, True, True], "d": [None, True, True]})
    m = measures(recs)
    assert (m["first_run"]["c"], m["first_run"]["R"]) == (2, 3)  # d's run 1 was not graded
    assert (m["every_run"]["c"], m["every_run"]["R"]) == (1, 3)  # and has no 3/3 verdict
    assert (m["all_runs"]["c"], m["all_runs"]["R"]) == (7, 9)
    assert question_scores(recs, "all_runs")["b"] == pytest.approx(2 / 3)


def test_difference_is_paired_by_question():
    a = records({str(i): [i % 2 == 0] * 3 for i in range(40)})
    d, (lo, hi), n = difference(a, a, "all_runs")
    assert (d, lo, hi, n) == (0, 0, 0, 40)
    lo, hi = bootstrap([0.0, 1.0] * 20)
    assert lo < 0.5 < hi
