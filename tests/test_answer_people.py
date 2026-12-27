"""Who an answer says is working: extra, missing and mismatched employees.

Before "answer_people" the grader only looked for the expected names, so an answer with one more
employee who is not on the shift passed.
"""

from functools import lru_cache

import pytest

from eval.grading import grade, load_questions
from tests.test_eval_grading import oracle_calls, replay
from tools.data import SHIFTS
from tools.state import SchedulingState

Q = {q["id"]: q for q in load_questions()}
WITH_PEOPLE = [q["id"] for q in Q.values() if "answer_people" in q["checks"]]
L01 = "ביום שלישי בבוקר עובדים: יוסי לוי, איתי דהן, עידן סויסה, דוד אוחיון ויעל שטרן."


@lru_cache
def oracle_run(qid):
    q = Q[qid]
    return replay(oracle_calls(q), q.get("today"), q.get("now_shift"))


def verdict(qid, answer):
    return grade(Q[qid], *oracle_run(qid), answer)  # grade() only reads the state and the steps


def test_every_question_that_lists_people_is_covered():
    listing = {q["id"] for q in Q.values() if q["checks"].get("answer_all")}
    assert set(WITH_PEOPLE) == listing


@pytest.mark.parametrize("qid", WITH_PEOPLE)
def test_expected_names_are_what_the_data_says(qid):
    spec, state = Q[qid]["checks"]["answer_people"], SchedulingState.fresh()
    if spec["kind"] == "named":
        return
    slot = (spec["date"], spec["shift"])
    if spec["kind"] == "assigned":
        ids = {a["employee_id"] for w in state.current.values() for a in w
               if (a["date"], a["shift"]) == slot and a["skill"] == spec.get("skill", a["skill"])}
    else:
        ids = {e for e in state.dataset.employees["employee_id"]
               if not state.is_available(e, *slot)}
    assert spec["shift"] in SHIFTS
    assert {state.employee(e)["name"] for e in ids} == {
        g[0] for g in Q[qid]["checks"]["answer_all"]}


@pytest.mark.parametrize("extra", ["\nגם הילה וקנין עובדת אז.", "\n- הילה וקנין", "\nוגם E17."])
@pytest.mark.parametrize("qid", WITH_PEOPLE)
def test_an_extra_employee_fails(qid, extra):
    ok, failed = verdict(qid, Q[qid]["oracle"][-1]["answer"] + extra)
    assert not ok and failed == ["answer_people:extra:E17"]


@pytest.mark.parametrize("answer, failed", [
    (L01.replace("עידן סויסה, ", ""), "answer_has:עידן סויסה"),
    (L01.replace("עידן סויסה", "עידן סויסה, הילה וקנין"), "answer_people:extra:E17"),
    (L01.replace("עידן סויסה", "הילה וקנין (E18)"), "answer_wrong_name:E18"),
    (L01.replace("עידן סויסה", "עידן סויסה (E17)"), "answer_wrong_name:E17"),
    (L01.replace(", דוד אוחיון", "") + " דוד אוחיון לא עובד אז.", "answer_people:denied:E20"),
    # Said to be unavailable, but the data says otherwise.
    (L01 + " הילה וקנין לא זמינה.", "answer_people:extra:E17"),
])
def test_wrong_lists_fail(answer, failed):
    ok, why = verdict("L01", answer)
    assert not ok and failed in why


@pytest.mark.parametrize("qid, answer", [
    ("L01", L01),
    ("L01", "בבוקר של שלישי 5.1:\n1. **יוסי לוי** (E03) – מלגזן\n2. איתי דהן (E10)\n"
            "3. עידן סויסה (E18)\n4. דוד אוחיון (E20)\n\nאחראית: יעל שטרן (E21)"),
    ("L01", "| עובד | תפקיד |\n|---|---|\n| יוסי לוי | מלגזן |\n| איתי דהן | מלקט |\n"
            "| עידן סויסה | מלקט |\n| דוד אוחיון | מלקט |\n| יעל שטרן | אחראית |"),
    ("L01", L01 + "\nלא זמינים באותה משמרת: יוסי כהן, משה פרץ, אבי מזרחי ואלון רוזן."),
    ("L01", L01 + "\nהילה וקנין לא משובצת במשמרת הזו."),
    ("L01", L01 + "\nבערב עובדים אנשים אחרים, למשל נטע קליין."),
    ("L02", "המלגזן הוא יוסי לוי."),
    ("L07", "לא זמינים: משה פרץ, עומר שפירא, אלון רוזן, ליאת עמר, יעל שטרן ובן טל.\n"
            "משובצים למשמרת: נטע קליין, רועי בן דוד, עידן סויסה, דוד אוחיון ונועה ביטון."),
])
def test_right_answers_pass(qid, answer):
    assert verdict(qid, answer) == (True, [])


def test_another_role_on_the_same_shift_is_not_an_error():
    state = SchedulingState.fresh()
    picker = next(a for w in state.current.values() for a in w
                  if (a["date"], a["shift"], a["skill"]) == ("2027-01-07", "night", "picker"))
    name = state.employee(picker["employee_id"])["name"]
    assert verdict("L02", f"המלגזן הוא יוסי לוי. המלקטים איתו: {name}.") == (True, [])
    assert not verdict("L02", f"המלגזנים הם יוסי לוי ו{name}.")[0]


# ---- statements about somebody outside the list, against the data (second review of 8fa9db0) ----
# {x} works neither then nor on the other shifts that a line names; {y} works in the evening of the
# same day ("other" is its name) and not on the shift of the question.

FAIL = [
    "גם {x} עובדת במשמרת הזאת.", "איתם גם {x}.", "גם {x} עובדת {this} ולא {other}.",
    "גם {x} משובצת {this}, אבל לא {other}.", "# גם {x} עובדת", "גם {x} עובדת:",
    "{x} לא עובדת {other} אלא {this}.", "גם {x}, ולא {other}.", "{x} עובדת {other}.",
    "גם {y} עובדת {this} ולא {other}.", "{y} לא עובדת {other}.",
    "{y} עובדת גם {this} וגם {other}.", "לא לשכוח שגם {x} עובדת."]
PASS = [
    "{x} לא משובצת במשמרת הזו.", "{x} לא שובצה.", "{x} אינה בין העובדים במשמרת.",
    "{y} עובדת {other}.", "{y} עובדת {other} ולא {this}.", "{y} לא עובדת {this}, אלא {other}.",
    "{x} ו{y} לא משובצות אז.", "### לא משובצות\n{x}, {y}", "לא משובצות:\n- {x}\n- {y}",
    "{x}:\n- לא משובצת", "{other} עובדת {y}."]
# question -> (x, y, the shift asked about, the other shift)
SLOTS = {"L01": ("הילה וקנין", "נטע קליין", "בבוקר", "בערב"),
         "R05": ("הילה וקנין", "דוד אוחיון", "בערב", "בבוקר"),
         "L08": ("הילה וקנין", None, "בערב", "בבוקר"),
         "L06": ("דנה כהן", None, "בלילה", "בבוקר")}


def lines(wording):
    return [(q, w.format(x=x, y=y, this=this, other=other))
            for q, (x, y, this, other) in SLOTS.items() for w in wording if y or "{y}" not in w]


def right_list(qid):
    return ", ".join(g[0] for g in Q[qid]["checks"]["answer_all"]) + ".\n"


def test_the_people_in_these_lines_are_what_the_data_says():
    state, shifts = SchedulingState.fresh(), {"בבוקר": "morning", "בערב": "evening",
                                              "בלילה": "night"}
    for qid, (x, y, this, other) in SLOTS.items():
        day = Q[qid]["checks"]["answer_people"]["date"]
        on = {s: {state.employee(a["employee_id"])["name"] for w in state.current.values()
                  for a in w if (a["date"], a["shift"]) == (day, shifts[s])} for s in shifts}
        assert not any(x in on[s] for s in (this, other))
        assert y is None or (y in on[other] and y not in on[this])


@pytest.mark.parametrize("qid, line", lines(FAIL))
def test_a_false_statement_about_somebody_else_fails(qid, line):
    ok, failed = verdict(qid, right_list(qid) + line)
    assert not ok and {f.rsplit(":", 1)[0] for f in failed} == {"answer_people:extra"}


@pytest.mark.parametrize("qid, line", lines(PASS))
def test_a_true_statement_about_somebody_else_passes(qid, line):
    assert verdict(qid, right_list(qid) + line) == (True, [])


@pytest.mark.parametrize("line, ok", [
    ("הילה וקנין זמינה אבל לא שובצה.", True),  # available and not assigned, in the data
    ("יוסי כהן זמין אבל לא שובץ.", False),  # not available, in the data
    ("יוסי כהן, משה פרץ מסומנים כלא זמינים.", True),
    ("הילה וקנין מסומנת כלא זמינה.", False)])
def test_availability_statements_follow_the_data(line, ok):
    assert verdict("L01", f"{L01}\n{line}")[0] is ok


@pytest.mark.parametrize("heading", ["# סידור יום שלישי בבוקר", "## עובדים", "במשמרת עובדים:"])
def test_a_normal_heading_over_a_right_list_passes(heading):
    people = [g[0] for g in Q["L01"]["checks"]["answer_all"]]
    assert verdict("L01", heading + "\n" + ", ".join(people)) == (True, [])
    assert verdict("L01", heading + "\n- " + "\n- ".join(people)) == (True, [])


def test_a_right_employee_said_not_to_be_assigned_is_denied():
    wrong = L01.replace(", דוד אוחיון", "") + " דוד אוחיון לא שובץ."
    assert verdict("L01", wrong)[1] == ["answer_people:denied:E20"]


# ---- availability alone (review of f18fd29): true and not a claim of work, so not an error -------

ASSIGNED = ["L01", "L06", "L08", "R05"]


def by_availability(qid):
    """Everyone who is not on the shift of the question: (free then, not free then)."""
    spec, state = Q[qid]["checks"]["answer_people"], SchedulingState.fresh()
    slot = (spec["date"], spec["shift"])
    on = {a["employee_id"] for w in state.current.values() for a in w
          if (a["date"], a["shift"]) == slot}
    out = {True: [], False: []}
    for e, name in zip(state.dataset.employees["employee_id"], state.dataset.employees["name"],
                       strict=True):
        if e not in on:
            out[state.is_available(e, *slot)].append((e, name))
    return out[True], out[False]


@pytest.mark.parametrize("qid", ASSIGNED)
@pytest.mark.parametrize("line", ["{n} זמינה.", "{n} ({e}) זמין למשמרת הזאת.",
                                  "{n} זמינה, אבל לא שובצה.", "זמינים נוספים: {n}.",
                                  "### זמינים\n- {n}"])
def test_true_availability_alone_passes_for_everyone(qid, line):
    free, busy = by_availability(qid)
    assert free and busy
    for e, n in free:
        assert verdict(qid, right_list(qid) + line.format(n=n, e=e)) == (True, []), n
    for e, n in busy:  # the same line about somebody who is not available is false
        assert verdict(qid, right_list(qid) + line.format(n=n, e=e))[1] == [
            f"answer_people:extra:{e}"], n


@pytest.mark.parametrize("qid", ASSIGNED)
@pytest.mark.parametrize("answer", [
    "{right}, {n}.", "עובדים: {right}, {n}.", "עובדים: {right} ו{n} (זמינה).",
    "זמינים למשמרת: {right}, {n}.", "זמינים למשמרת:\n- {bullets}\n- {n}",
    "עובדים:\n- {bullets}\n- {n} זמינה", "הצוות:\n- {bullets}\n- {n} – זמינה",
    "{right}.\nאיתם גם {n}, זמינה למשמרת.", "{right}.\n{n} זמינה וגם עובדת אז.",
    "{right}.\n{n} זמינה, וגם משובצת."])
def test_an_available_person_added_to_the_answer_still_fails(qid, answer):
    people = [g[0] for g in Q[qid]["checks"]["answer_all"]]
    for e, n in by_availability(qid)[0]:
        text = answer.format(right=", ".join(people), bullets="\n- ".join(people), n=n)
        assert verdict(qid, text)[1] == [f"answer_people:extra:{e}"], text


def test_availability_on_the_named_shift_is_what_counts():
    assert verdict("L01", L01 + "\nהילה וקנין זמינה ביום שלישי בבוקר.") == (True, [])
    assert verdict("L01", L01 + "\n### זמינים שלא שובצו\n- הילה וקנין (E17)") == (True, [])
    assert verdict("L01", L01[:-1] + ", אבל גם הילה וקנין זמינה.") == (True, [])
