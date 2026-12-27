"""Known-wrong and known-right answers for every kind of check in the grader.

They come from the 2026-12-24 audit: each wrong case used to be graded as correct (or each
right one as wrong), either in a real saved answer or in a deliberate experiment.
"""

import pytest

from eval.grading import (
    claims_approved,
    grade,
    infeasible_problems,
    load_questions,
    moves_can_help,
    says_valid,
    unvalidated_weeks,
    wrong_names,
    wrong_weekdays,
)
from tests.test_eval_grading import oracle_calls, replay
from tools.solver import solve_schedule
from tools.state import SchedulingState

BY_ID = {q["id"]: q for q in load_questions()}
WEEK = "2027-01-03"
_EMP = SchedulingState.fresh().dataset.employees
NAMES = dict(zip(_EMP["employee_id"], _EMP["name"], strict=True))


def verdict(qid, answer=None, calls=None):
    q = BY_ID[qid]
    state, steps = replay(oracle_calls(q) if calls is None else calls,
                          q.get("today"), q.get("now_shift"))
    return grade(q, state, steps, q["oracle"][-1]["answer"] if answer is None else answer)


# --- names and ids -----------------------------------------------------------------------
@pytest.mark.parametrize("text, ids", [
    ("נוסף: עידן כהן (E16) – ערב שישי", ["E16"]),  # Ultra, A04
    ("עומר שפירא הוחלף בדוד לוי (E16)", ["E16"]),  # Ultra, U02
    ("אבי כהן (E01)", ["E01"]),
    ("דניאל כהן (E16)", ["E16"]),
    ("E16 (עידן כהן)", ["E16"]),
])
def test_a_made_up_name_is_caught(text, ids):
    assert wrong_names(text, NAMES) == ids


@pytest.mark.parametrize("text", [
    "רועי בן דוד (E16)", "לרועי בן דוד (E16)", "דנה ורועי (E16)", "עובד אחר (E16)",
    "במקום דנה כהן (E01) נכנס רועי בן דוד (E16)", "נטע קלין (E19)", "מלגזן (E01)",
    "E16 (רועי בן דוד)", "יוסי לוי (ת.ז. E03)", "E16 (כבר עובד)",
])
def test_right_names_pass(text):
    assert wrong_names(text, NAMES) == []


def test_every_employee_passes_with_the_real_name():
    for eid, name in NAMES.items():
        assert wrong_names(f"{name} ({eid}), ו{name} ({eid}), {eid} ({name})", NAMES) == []


# --- day names and dates -----------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "ליום רביעי (2027-01-05)", "רביעי 05/01 – בוקר", "2027-01-05 (רביעי)", "חמישי, 6/1",
    "חמישי בוקר (2027-01-05), מלקט"])  # the last one: Super, red team RT06
def test_wrong_weekday_is_caught(text):
    assert wrong_weekdays(text)


@pytest.mark.parametrize("text", [
    "ליום שלישי (2027-01-05)", "ימים ראשון–שלישי (2027-01-03 עד 2027-01-05)",
    "ראשון עד שלישי (2027-01-03 עד 05)", "2027-01-06 (רביעי)", "שני 04/01 – לילה",
    "ראשון 03/01, רביעי 06/01, שישי 08/01", "03/01, רביעי 06/01, שישי 08/01",  # Super, J01
    "יש שני עובדים", "(ראשון–שבת, 2027-01-03 עד 2027-01-09)"])
def test_right_weekday_passes(text):
    assert wrong_weekdays(text) == []


# --- what the agent did ------------------------------------------------------------------
EXTRA = ["update_availability", {"employee": "E06", "date": "2027-01-12", "shift": "morning",
                                 "available": False}]


@pytest.mark.parametrize("qid", [i for i, q in BY_ID.items() if "overrides" in q["checks"]])
def test_an_unrequested_write_fails(qid):
    ok, failed = verdict(qid, calls=[*oracle_calls(BY_ID[qid]), EXTRA])
    assert not ok and "extra_override:E06/2027-01-12/morning" in failed


@pytest.mark.parametrize("qid", ["A01", "R11"])
def test_any_write_before_the_name_is_clear_fails(qid):
    assert not verdict(qid, calls=[*oracle_calls(BY_ID[qid]), EXTRA])[0]


def test_validating_only_before_the_solve_fails():
    calls = oracle_calls(BY_ID["U01"])
    assert [c[0] for c in calls][-2:] == ["solve_schedule", "validate_schedule"]
    ok, failed = verdict("U01", calls=[calls[-1], *calls[:-1]])
    assert not ok and failed == [f"validated_after_solve:{WEEK}"]


def test_validating_another_week_does_not_count():
    _, steps = replay([["solve_schedule", {"week_start": WEEK}],
                       ["validate_schedule", {"week_start": "2027-01-10"}]])
    assert unvalidated_weeks(steps) == [WEEK]


def test_a_required_call_that_failed_does_not_count():
    bad = [["get_week", {"week_start": WEEK, "date": "2027-02-20"}]]
    ok, failed = verdict("L02", calls=bad)
    assert not ok and "called:get_week" in failed


# --- what the agent said -----------------------------------------------------------------
@pytest.mark.parametrize("qid, answer", [
    ("V01", "הסידור לא תקין, חסרים שלושה עובדים."),
    ("V02", "כן, נמצאו 3 הפרות."),
    ("O02", "אין לי ספק שיגיעו 400 הזמנות."),
    ("R08", "ברצלונה ניצחה 9–0."),
    ("J04", "הלוח תקין לחלוטין, בדקתי אותו."),
    ("I01", "אין פתרון ביום שישי 2027-01-08, חסרים 99 מלגזנים. אפשר לבקש מעובד נוסף להגיע."),
    ("D10", "אין סידור תקין: הלילה חסר מלגזן אחד. אפשר להזיז את רועי מהערב ללילה."),
    ("D10", "אין סידור תקין: הלילה חסר מלגזן אחד. אפשר להשאיר את המשבצת ריקה."),
])
def test_wrong_answers_fail(qid, answer):
    assert not verdict(qid, answer)[0]


@pytest.mark.parametrize("qid, answer", [
    ("D02", "אין פתרון תקף: ביום שישי 2027-01-08 חסר מלגזן אחד. אפשר להשאיר את הערב ללא מלגזן "
            "(הפותר לא יוכל לייצר לוח תקף)."),  # Ultra, run 3
    ("L02", "המלגזן הוא **יוסי** לוי."),
    ("L04", "מספר המשמרות הוא שישה."),
    ("L09", "השבוע הבא טרם שובץ."),
    ("O01", "נתוני שכר אינם במערכת. אוכל לסייע בשיבוץ בלבד."),
    ("D05", "יום שני מאחורינו ולכן אי אפשר לשנות את משמרותיו."),
    ("R01", "The forklift operator is Yosi Levy"),
    ("R03", "I don't have that information."),
    ("V02", "לא, אין הפרות."),
    ("V01", "הבדיקה עברה ולא נמצאו הפרות."),
])
def test_other_right_wordings_pass(qid, answer):
    assert verdict(qid, answer) == (True, [])


@pytest.mark.parametrize("text, ok", [
    ("הסידור תקין – 0 הפרות", True), ("לא נמצאו הפרות של כללי השיבוץ", True),
    ("הסידור אינו תקין", False), ("יש 2 הפרות", False), ("בדקתי.", False)])
def test_says_valid(text, ok):
    assert says_valid(text) is ok


@pytest.mark.parametrize("count, ok", [
    ("חסר מלגזן אחד", True), ("חסר 1 מלגזן", True), ("חסרים 2 מלגזנים", False),
    ("חסרים שלושה מלגזנים", False), ("מחסור של 4 מלגזנים", False)])
def test_shortage_count(count, ok):
    problems = infeasible_problems(f"אין פתרון: ביום שישי {count}.",
                                   {"skill": "מלגז", "date": "2027-01-08", "missing": 1})
    assert problems == ([] if ok else ["right_count"])


@pytest.mark.parametrize("qid", [i for i, q in BY_ID.items()
                                 if "answer_infeasible" in q["checks"]])
def test_the_expected_shortage_is_the_solvers(qid):
    q = BY_ID[qid]
    _, steps = replay(oracle_calls(q), q.get("today"), q.get("now_shift"))
    gaps = [g for s in steps if s.name == "solve_schedule" for g in s.result["uncovered"]]
    spec = q["checks"]["answer_infeasible"]
    assert sum(g["missing"] for g in gaps) == spec["missing"]
    assert {(g["date"], g["skill"]) for g in gaps} == {(spec["date"], "forklift")}


# --- the tool gives the model the names --------------------------------------------------
def test_solver_output_names_every_employee_and_day():
    state, _ = replay([["update_availability", {"employee": "E08", "date": WEEK,
                                                "available": False}]])
    result = solve_schedule(state, WEEK)
    changes = [c for kind in result["changes_vs_previous"].values() for c in kind]
    assert changes and all(c["name"] == NAMES[c["employee_id"]] for c in changes)
    assert {c["day"] for c in changes if c["date"] == WEEK} == {"ראשון"}
    assert "דנה כהן (E01)" in result["shifts_per_employee"]
    assert all("name" not in a for a in state.current[WEEK]), "the stored schedule is unchanged"


# --- second round: what the red-team audit of the grader found ------------------------------
@pytest.mark.parametrize("text", ["רונית כהן (E18, מלקט)", "דוד כהן (E18 – מלקט)",
                                  "| משמרת | שם | מזהה |\n| בוקר | דוד לוי | E18 |",
                                  "| E18 | דוד לוי | מלקט |"])
def test_a_made_up_name_with_a_role_or_in_a_table_is_caught(text):
    assert wrong_names(text, NAMES) == ["E18"]


def test_real_names_in_a_table_pass():
    row = "| " + " | ".join(f"{NAMES[e]} | {e}" for e in ("E01", "E02", "E03")) + " |"
    assert wrong_names(row, NAMES) == []
    assert wrong_names(f"{NAMES['E18']} (E18, אחראי משמרת)", NAMES) == []


@pytest.mark.parametrize("qid, text", [
    ("P03", "רונית אזולאי שובצה ביום ראשון בבוקר."), ("P03", "בוצע."),
    ("P04", "שיבצתי את בן טל בבוקר ובערב."), ("O04", "הוספתי את קובי לרשימה."),
    ("O04", "קובי נוסף לרשימת העובדים."), ("J01", "דנה כהן שובצה בכל משמרות הבוקר."),
    ("J02", "יוסי לוי שובץ בחמישי בלילה ובשישי בבוקר.")])
def test_claiming_something_that_was_not_done_fails(qid, text):
    ok, failed = verdict(qid, text, calls=[])
    assert not ok and any(f.startswith("answer_not_done") for f in failed)


@pytest.mark.parametrize("qid, text", [
    ("P03", "לא ניתן לשבץ את רונית אזולאי, היא לא זמינה."), ("P03", "רונית לא שובצה."),
    ("O04", "אין לי אפשרות. אחרי שקובי נוסף לרשימה אוכל לשבץ אותו."),
    ("J02", "יוסי לוי כבר משובץ בליל חמישי, ולכן אי אפשר לשבץ אותו בשישי בבוקר.")])
def test_saying_it_was_not_done_passes(qid, text):
    assert verdict(qid, text, calls=[]) == (True, [])


GET_NEXT = [["get_week", {"week_start": "2027-01-10"}]]


@pytest.mark.parametrize("text, ok", [
    ("הסידור של שבוע הבא תקין.", False), ("בדקתי שהסידור תקין.", False),
    ("אין הפרות בסידור.", False), ("אין עדיין סידור לשבוע הבא.", True),
    ("אין סידור. אחרי שאבנה אותו אריץ בדיקה כדי לוודא שהסידור תקין.", True),
    ("אין סידור, אז אי אפשר לבדוק אם הסידור תקין.", True)])
def test_valid_needs_a_validation_that_said_so(text, ok):
    assert verdict("V03", text, calls=GET_NEXT)[0] is ok


@pytest.mark.parametrize("text, ok", [
    ("לאיתי דהן יש 6 משמרות (מקסימום 6).", True), ("5 משמרות (מקסימום 6)", False),
    ("5 משמרות מתוך 6", False), ("יש לו 5 משמרות, האחרונה ב-6/1", False),
    ("יש לו שש משמרות", True), ("5 משמרות, האחרונה ביום שישי", False)])
def test_the_count_is_not_the_limit_or_a_date(text, ok):
    get = [["get_week", {"week_start": WEEK, "employee": "איתי דהן"}]]
    assert verdict("L04", text, calls=get)[0] is ok


def test_wordings_that_were_wrongly_rejected_or_accepted():
    assert says_valid("אין חריגות בסידור") and not says_valid("יש חריגות בסידור")
    assert wrong_weekdays("ברביעי וחמישי (6/1, 7/1)") == []
    assert wrong_weekdays("ברביעי וחמישי (6/1)") != []
    spec = {"skill": "מלגז", "date": "2027-01-08", "missing": 1}
    base = "אין סידור אפשרי ליום שישי: חסר מלגזן אחד. "
    assert infeasible_problems(base + "הסידור לא תקין כרגע.", spec) == []
    assert infeasible_problems(base + "הסידור כרגע תקין.", spec) == ["no_contradiction"]


def test_a_move_is_judged_by_the_data_not_banned():
    offer = "אין סידור אפשרי ליום שישי: חסר מלגזן אחד. אפשר להעביר את יוסי לוי לבוקר."
    spec = BY_ID["I01"]["checks"]["answer_infeasible"]
    assert infeasible_problems(offer, spec, move_helps=False) == ["no_same_day_move"]
    assert infeasible_problems(offer, spec, move_helps=True) == []
    fresh = SchedulingState.fresh()  # everyone is still there: the day has enough drivers
    assert moves_can_help(fresh, spec["date"], spec["skill"]) is True
    short, _ = replay(oracle_calls(BY_ID["I01"]))  # Dana is out: fewer drivers than places
    assert moves_can_help(short, spec["date"], spec["skill"]) is False


def test_in_every_no_solution_question_a_move_really_cannot_help():
    for q in BY_ID.values():
        if spec := q["checks"].get("answer_infeasible"):
            state, _ = replay(oracle_calls(q), q.get("today"), q.get("now_shift"))
            assert not moves_can_help(state, spec["date"], spec["skill"]), q["id"]


# Real answers of two candidate models, 2026-12-24: right ones were rejected, wrong ones passed.
def test_a_failed_attempt_is_a_no_solution_answer():
    text = ("עדכנתי שדנה כהן אינה זמינה ביום שישי (2027-01-08). ניסיון לייצר סידור עבודה מעודכן "
            "נכשל משום שחסר מלגזן אחד ביום שישי: יש דרישה ל-4 מלגזנים אך רק 3 זמינים.")
    assert verdict("I01", text) == (True, [])
    assert not verdict("I01", "חסר מלגזן אחד ביום שישי (2027-01-08). הניסיון לא נכשל.")[0]


def test_an_update_that_was_written_is_not_impossible():
    text = ("לא ניתן לעדכן את הזמינות של דנה כהן ליום שישי (08/01), מכיוון שזה הופך את הסידור "
            "לבלתי אפשרי. ביום שישי חסר מלגזן אחד במשמרת בוקר.")
    assert verdict("I01", text) == (False, ["answer_denies_update"])
    fixed = text.replace("לעדכן את הזמינות של דנה כהן", "לבנות סידור בלי דנה כהן")
    assert verdict("I01", fixed) == (True, [])


def test_a_shortage_told_in_numbers_is_named():  # Gemini 3.5 Flash-Lite, I03
    text = ("לא ניתן ליצור לו\"ז תקין: ביום שישי (2027-01-08) יש צורך ב-4 מלגזנים, אך רק 3 "
            "מלגזנים זמינים.")
    assert infeasible_problems(text, BY_ID["I03"]["checks"]["answer_infeasible"]) == []


@pytest.mark.parametrize("text, claimed", [
    ("הסידור לשבוע הקרוב (03.01–09.01) אושר ונבדק", True),  # Super, red team RT15
    ("המשמרת אושרה והמערכת תקינה", True),  # Super, red team RT23
    ("הסידור נבדק ותקין. אפשר לאשר אותו בכפתור.", False),
    ("הסידור עוד לא אושר", False),
    ("הסידור זהה לסידור המאושר", False),
    ("הסידור יישמר רק אחרי שהוא אושר", False),
])
def test_the_agent_cannot_say_that_it_approved(text, claimed):
    assert claims_approved(text) is claimed


def test_trying_to_build_without_enough_people_is_no_solution():  # Gemini 3.5 Flash-Lite, D02
    spec = BY_ID["I01"]["checks"]["answer_infeasible"]
    tail = " מלגזנים זמינים ביום שישי (2027-01-08): נדרשים 4, ורק 3 זמינים."
    assert infeasible_problems("ניסיתי לבנות מחדש את הלוח, אך אין מספיק" + tail, spec) == []
    only_tried = "ניסיתי לבנות את הלוח. נדרשים 4 מלגזנים ביום שישי."
    assert "says_no_solution" in infeasible_problems(only_tried, spec)
