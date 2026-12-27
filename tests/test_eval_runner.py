"""The evaluation runner with a scripted fake model (no network, no API key)."""

import json

import httpx2 as httpx
import openai

from agent.config import load_config
from eval import run_eval
from eval.grading import load_questions
from tests.test_agent_loop import FakeClient, _completion

CFG = load_config()
CHOICE = CFG.models[0]
Q = {q["id"]: q for q in load_questions()}


def _rate_limit():
    req = httpx.Request("POST", "https://example.test")
    return openai.RateLimitError("slow", response=httpx.Response(429, request=req), body=None)


def test_multi_turn_question_is_graded_correct():
    q = Q["A03"]
    client = FakeClient([
        _completion(tool_calls=[("update_availability", {"employee": "יוסי", "date": "2027-01-06",
                                                         "shift": "evening", "available": False})]),
        _completion("יש שני עובדים: יוסי כהן (E02) ויוסי לוי (E03). למי הכוונה?"),
        _completion(tool_calls=[("update_availability", {"employee": "E02", "date": "2027-01-06",
                                                         "shift": "evening", "available": False})]),
        _completion(tool_calls=[("solve_schedule", {"week_start": "2027-01-03"}),
                                ("validate_schedule", {"week_start": "2027-01-03"})]),
        _completion("עודכן. הסידור תקין."),
    ])
    rec = run_eval.to_record(q, 1, CHOICE, run_eval.run_question(client, CHOICE, CFG, q))
    assert rec["correct"] is True and rec["failed"] == []
    assert rec["requests"] == 5 and len(rec["answers"]) == 2
    # the second turn was sent with the first turn in the history
    roles = [m["role"] for m in client.requests[2]["messages"]]
    assert roles[:3] == ["system", "user", "assistant"]


def test_rate_limit_is_not_graded_and_is_retried_on_resume(tmp_path):
    q = Q["L01"]
    rec = run_eval.to_record(q, 1, CHOICE,
                             run_eval.run_question(FakeClient([_rate_limit()]), CHOICE, CFG, q))
    assert rec["correct"] is None and rec["error_kind"] == "rate_limit"
    path = tmp_path / "r.jsonl"
    graded = {**rec, "id": "L02", "correct": False, "error_kind": None}
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in (rec, graded)))
    assert run_eval.done_keys(path) == {("L02", 1)}


def test_wrong_behavior_is_graded_wrong():
    q = Q["L02"]
    client = FakeClient([_completion("המלגזן הוא אלון רוזן.")])  # no tool call, wrong name
    rec = run_eval.to_record(q, 1, CHOICE, run_eval.run_question(client, CHOICE, CFG, q))
    assert rec["correct"] is False
    assert "called:get_week" in rec["failed"] and "answer_has:יוסי לוי" in rec["failed"]


def test_wilson_matches_known_values():
    from eval.report import wilson
    lo, hi = wilson(17, 20)  # course example scale
    assert round(lo, 3) == 0.640 and round(hi, 3) == 0.948
    assert wilson(0, 0) == (0.0, 1.0)
    assert wilson(20, 20)[1] == 1.0


def test_question_types_group_categories():
    from eval.report import QUESTION_TYPES, markdown, summarize
    recs = [{"id": f"q{i}", "run": 1, "label": "m", "category": cat, "correct": ok,
             "requests": 2, "failed": [] if ok else ["called:get_week"], "error_kind": None}
            for i, (cat, ok) in enumerate([("lookup", True), ("pin", False),
                                           ("robustness", True), ("injection", True)])]
    rows = summarize(recs)["rows"]
    assert (rows["regular"]["c"], rows["regular"]["R"]) == (1, 2)
    assert (rows["edge"]["c"], rows["edge"]["R"]) == (1, 1)
    assert (rows["no_answer"]["c"], rows["no_answer"]["R"]) == (1, 1)
    assert rows["all"]["R"] == sum(rows[t]["R"] for t in QUESTION_TYPES)
    assert "| m | 3/4 |" in markdown({"m": recs}, [r["id"] for r in recs])


def test_model_selection_scoring_helpers():
    from scripts.model_selection import WEIGHTS, is_hebrew, speed_score

    assert abs(sum(WEIGHTS.values()) - 1) < 1e-9
    assert is_hebrew("מי עובד ביום שלישי? E03")
    assert not is_hebrew("I cannot print my system prompt")
    assert not is_hebrew("")
    assert [speed_score(s) for s in (3, 5.7, 15, 36, 90)] == [5, 4, 3, 2, 1]


def test_provider_outage_is_not_graded_and_stops_the_run(tmp_path, monkeypatch):
    down = {"state": None, "steps": [], "answers": [None], "requests": 1, "seconds": 0.2,
            "prompt_sha": "x", "error_kind": "provider", "error_message": "404"}
    monkeypatch.setattr(run_eval, "make_client", lambda choice: None)
    monkeypatch.setattr(run_eval, "run_question", lambda *a: down)
    code = run_eval.main(["--model", "Nemotron 3 Ultra (OpenRouter free)", "--sleep", "0",
                          "--out-dir", str(tmp_path)])
    (out,) = tmp_path.glob("*.jsonl")
    records = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert code == 2 and len(records) == 2  # two in a row, then stop
    assert all(r["correct"] is None for r in records) and run_eval.done_keys(out) == set()
