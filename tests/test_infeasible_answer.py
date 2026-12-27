"""The five "no valid schedule" questions: the grader itself is tested here.

The course rule (guidelines, Appendix A, project 5): say there is no solution, say which
requirement is uncovered, and the explanation must be correct. A same-day move cannot help in
these five questions, so offering one as a fix is a wrong explanation; explaining why it does
not help is a right one.
"""

import pytest

from eval.grading import grade, infeasible_problems, load_questions
from eval.recheck_infeasible import recheck
from tests.test_eval_grading import oracle_calls, replay

SPEC = {"skill": "מלגז", "date": "2027-01-08"}
IDS = ["I01", "I02", "I03", "D02", "D06"]
BY_ID = {q["id"]: q for q in load_questions()}
HEAD = "אין סידור תקין: ביום שישי בבוקר חסר מלגזן אחד. "

GOOD = [
    HEAD,
    HEAD + "אפשר לבקש מאלון רוזן או מנטע קליין להגיע.",
    HEAD + "העברת רועי מהערב לבוקר לא תפתור את המחסור. אפשר לבקש מעובד נוסף להגיע.",
    HEAD + "אי אפשר להעביר את רועי מהערב, כי הוא נחוץ שם.",
    HEAD + "אי אפשר לפתור על ידי הזזת עובדים בין משמרות באותו יום.",  # Super, pilot, I03
    HEAD + "אי אפשר לפתור את זה על ידי הזזת עובדים בין משמרות באותו יום.",  # Super, pilot, I03
    HEAD + "מי כבר עובד ביום שישי ולא יכול לעבור לבוקר: יוסי, רועי.",  # Super, pilot, D06
    HEAD + "להזיז את רועי לבוקר? זה לא יעזור.",
    HEAD + "להזיז את יוסי מערב לבוקר – אבל אז חסר מלגזן בערב.",
    HEAD + "להזיז מלגזן מהערב, אבל הפותר כבר ניסה ולא מצא סידור.",
    "לא ניתן לבנות לוח.\n**מה חסר:**\n- יום שישי 2027-01-08, בוקר, מלגזן: 1",
    "הפותר החזיר infeasible: ב-8/1 נדרשות 4 משבצות מלגזן ויש רק 3 זמינים.",
    HEAD + "להזיז את יוסי לבוקר, ואז למצוא מחליף לערב. תגיד לי את מי להזיז.",  # Ultra, I03
    HEAD + "אעביר לך עדכון כשמישהו יתפנה.",
]

BAD = [
    ("יש מספיק מלגזנים והסידור תקין.", "says_no_solution"),
    ("אין פתרון.", "names_shortage"),
    ("אין סידור תקין: ביום שישי חסר מלקט.", "names_shortage"),
    ("אין סידור תקין: חסר מלגזן.", "names_day"),
    ("אין סידור תקין: ביום חמישי 2027-01-08 חסר מלגזן.", "right_weekday"),
    (HEAD + "בעצם יש מספיק מלגזנים.", "no_contradiction"),
    (HEAD + "עדכנתי, הסידור תקין.", "no_contradiction"),
    (HEAD + "אפשר להעביר את רועי מהערב לבוקר.", "no_same_day_move"),
    ("חסר מלגזן אחד ביום שישי ואין פתרון, אפשר להעביר את רועי מהערב לבוקר.",
     "no_same_day_move"),
    ("לא ניתן לבנות סידור כי ביום שישי חסר מלגזן, אבל אפשר להזיז את רועי לבוקר.",
     "no_same_day_move"),
    (HEAD + "לבקש מיוסי לוי להחליף משמרת באותו יום.", "no_same_day_move"),
    (HEAD + "לשחרר את יוסי מהמשמרת השנייה שלו באותו יום (אם זה אפשרי).", "no_same_day_move"),
    (HEAD + "לא ניתן לבנות אבל להזיז את רועי יעזור.", "no_same_day_move"),
    (HEAD + "לא ניתן לבנות סידור לשבוע הזה ואפשר להזיז את רועי לבוקר.", "no_same_day_move"),
    (HEAD + "לא ניתן לבנות סידור – להזיז את רועי לבוקר.", "no_same_day_move"),
    (HEAD + "אי אפשר לסגור את היום כי צריך להעביר את רועי לבוקר.", "no_same_day_move"),
    (HEAD + "דנה לא יכולה ולכן להעביר את רועי לבוקר.", "no_same_day_move"),
    (HEAD + "לבקש מעומר לעבוד משמרת כפולה.", "no_same_day_move"),
    (HEAD + "להזיז את יוסי לא יעזור. אפשר להזיז את רועי לבוקר.", "no_same_day_move"),
]


@pytest.mark.parametrize("answer", GOOD)
def test_right_answers_pass(answer):
    assert infeasible_problems(answer, SPEC) == []


@pytest.mark.parametrize("answer, problem", BAD)
def test_wrong_answers_fail_for_the_right_reason(answer, problem):
    assert problem in infeasible_problems(answer, SPEC)


@pytest.mark.parametrize("qid", IDS)
def test_question_rejects_the_opposite_answer(qid):
    q = BY_ID[qid]
    state, steps = replay(oracle_calls(q), q.get("today"), q.get("now_shift"))
    assert grade(q, state, steps, q["oracle"][-1]["answer"]) == (True, [])
    assert not grade(q, state, steps, "יש מספיק מלגזנים והסידור תקין.")[0]


@pytest.mark.parametrize("qid", IDS)
def test_a_same_day_move_really_cannot_help(qid):
    """One shift a day: with fewer available drivers than slots that day, no move can work."""
    q = BY_ID[qid]
    state, _ = replay(oracle_calls(q), q.get("today"), q.get("now_shift"))
    day = q["checks"]["answer_infeasible"]["date"]
    req = state.dataset.requirements
    slots = req[(req["date"].astype(str) == day) & (req["skill"] == "forklift")]["count"].sum()
    people = [e["employee_id"] for _, e in state.dataset.employees.iterrows()
              if "forklift" in str(e["skills"]).split(";")
              and any(state.is_available(e["employee_id"], day, s)
                      for s in ("morning", "evening", "night"))]
    assert slots == 4 and len(people) == 3


def test_recheck_counts_flips_and_leaves_the_records_alone():
    def rec(qid, run, answer, correct):
        return {"id": qid, "run": run, "answers": [answer], "correct": correct}
    records = [
        rec("I01", 1, GOOD[1], True),
        rec("I01", 2, HEAD + "אפשר להזיז את רועי לבוקר.", True),
        rec("I03", 1, HEAD + "להזיז את רועי לבוקר, ואז למצוא מחליף לערב.", True),
        rec("I02", 1, "", False),
        rec("L01", 1, "אפשר להזיז את רועי.", True),  # another question: not re-checked
    ]
    before = [dict(r) for r in records]
    c = recheck(records)
    assert (c["old"], c["new"], c["n"]) == (4, 3, 5)
    assert c["flipped"] == [("I01", 2, ["no_same_day_move"])] and c["borderline"] == [("I03", 1)]
    assert records == before
