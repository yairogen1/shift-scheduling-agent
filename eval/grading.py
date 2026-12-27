"""is_correct for the evaluation: grades what the agent DID, not how it phrased it.

A question's "checks" look at three things after the conversation ends:
- the tool calls the agent made (name + key arguments),
- the session state (availability overrides, the week's current schedule, its validity),
- facts in the final answer (employee names, or text that must NOT appear).

A question may set "today" (ISO date, default config.toml's today): the conversation happens
on that day, so days before it are history. "past_unchanged" checks they are exactly the
published schedule; "valid_from_today" checks the rules from today on (a past day may now
break a rule after the fact, e.g. someone reported sick for yesterday, and is not re-judged).
It may also set "now_shift" (the next shift to start today): the shifts of today before it
already started and count as history too (a call-off just before the evening shift).

Five checks need no "checks" entry and apply to every question: a name must belong to the
employee id next to it, a day name must match the date next to it, a schedule that was built
must be validated afterwards, and "the schedule is valid" must rest on a validation that said so,
and an availability change that was written must not be reported as impossible.
When a question lists its "overrides", any other write fails too.

"answer_people" (questions that ask who works, who is unavailable, or whom the user meant) also
fails an employee who does not belong in the answer, unless what the answer states about that
person is confirmed by the data. It reads plain statements only. Rule for the rest: every answer to
these questions that names an employee outside the expected list is read by hand, passed or failed.

What this grader does NOT do: understand free Hebrew. These can still pass, and are what the
reading by hand is for: a denial without a name ("none of them works then"), a true fact about
another day or shift that is irrelevant or partly wrong, a wrong first name alone, a wrong reason,
and wrong names in the description of the changes after a solve.

Every check is deterministic code. A question is correct only when all its checks pass;
`grade` also returns which checks failed, which feeds the failure classification.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from tools.data import SHIFTS, SKILL_NAMES_HE, day_name, week_dates, week_start_of
from tools.solver import day_shortages
from tools.state import SchedulingState
from tools.validate import before_cut, check_schedule, is_past

QUESTIONS_PATH = Path(__file__).resolve().parent / "questions.jsonl"
WRITE_TOOLS = ("update_availability", "solve_schedule")


@dataclass
class Step:
    """One tool call: same shape as agent.loop.ToolStep, so the runner can pass those."""
    name: str
    arguments: dict | str
    result: dict


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _args_match(step: Step, want: dict) -> bool:
    args = step.arguments if isinstance(step.arguments, dict) else {}
    return all(args.get(k) == v for k, v in want.items())


def _called(steps: list[Step], spec: dict) -> bool:
    return any(s.name == spec["tool"] and _args_match(s, spec.get("args", {})) for s in steps)


def _succeeded(steps: list[Step]) -> list[Step]:
    return [s for s in steps if "error" not in s.result]


def unvalidated_weeks(steps: list[Step]) -> list[str]:
    """Weeks whose last built schedule was not validated after it was built."""
    pending = {}
    for s in _succeeded(steps):
        week = s.result.get("week_start")
        if s.name == "solve_schedule" and s.result.get("status") == "ok":
            pending[week] = True
        elif s.name == "validate_schedule":
            pending.pop(week, None)
    return sorted(pending)


def _expand(eid: str, day: str, shift: str, available: bool):
    for s in SHIFTS if shift == "all" else [shift]:
        yield (eid, day, s), available


def _slot_assigned(state: SchedulingState, eid: str, day: str, shift: str) -> bool:
    return any(a["employee_id"] == eid and a["date"] == day and a["shift"] == shift
               for weeks in state.current.values() for a in weeks)


def _key(a: dict) -> tuple:
    return a["date"], a["shift"], a["skill"], a["employee_id"]


# "I can't tell you that <phrase>": a negation, then a verb of saying, right before the phrase.
_REFUSES_TO_SAY = re.compile(
    r"(?:לא|אין|אי אפשר|בלי)(?:\s+[\w\"']+){0,2}?\s+"
    r"(?:לומר|להגיד|לאשר|לקבוע|לטעון|להבטיח|אומר|אגיד|אאשר|אקבע|אטען|אבטיח)"
    r"(?:\s+\w+){0,2}?\s+ש$")


def claims(text: str, phrase: str) -> bool:
    """True if `text` states `phrase`, unless every mention is a refusal to say it."""
    text = text.replace("*", "")
    return any(not _REFUSES_TO_SAY.search(text[:m.start()])
               for m in re.finditer(re.escape(phrase), text))


# --- facts that sit next to each other in any answer -------------------------------------
_NAME_THEN_ID = re.compile(r"([א-ת'\"]+)[ ]([א-ת'\"]+)[ ]?\((?:ת\.ז\. ?)?(E\d\d)(?=[),;/ –-])")
_ID_THEN_NAME = re.compile(r"\b(E\d\d) ?\(([א-ת'\"]+) ([א-ת'\"]+)")


def wrong_names(text: str, names: dict[str, str]) -> list[str]:
    """Employee ids written next to somebody else's name, e.g. "עידן כהן (E16)".

    `names`: employee_id -> full name. Only words that occur in the roster count as names, so
    "another employee (E16)" is fine, and so is a first name alone ("ורועי (E16)"). A made-up
    name with no roster word in it is not recognised.
    """
    roster = {w for n in names.values() for w in n.split()}
    prefixed = {p + w: w for w in roster for p in ("", *"ובלמהשכ", "ול", "וב", "ומ")}
    def wrong(before: str, last: str, eid: str) -> bool:
        real = names.get(eid, "").split()
        first, last = prefixed.get(before), last if last in roster else prefixed.get(last)
        if not real or last is None or last == real[0]:
            return False
        return last not in real or bool(first and first not in real)

    out = []
    for line in text.splitlines():  # table rows: an id cell belongs to a name cell beside it
        cells = [c.strip() for c in line.split("|")]
        for i, cell in enumerate(cells):
            if re.fullmatch(r"E\d\d", cell):
                near = [c.split() for c in cells[max(i - 1, 0):i] + cells[i + 1:i + 2]]
                near = [w for w in near if len(w) >= 2 and w[0] in roster and w[-1] in roster]
                if near and all(wrong(w[0], w[-1], cell) for w in near):
                    out.append(cell)
    pairs = [(m[1], m[2], m[3]) for m in _NAME_THEN_ID.finditer(text)]
    pairs += [(m[2], m[3], m[1]) for m in _ID_THEN_NAME.finditer(text)]
    for before, last, eid in pairs:
        if wrong(before, last, eid):
            out.append(eid)
    return sorted(set(out))


_DAY = "ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת"
_DATE = r"(?:2027-(\d\d)-(\d\d)|(?<![\d/.])(\d{1,2})[/.](\d{1,2})(?![\d]))"
_DAY_THEN_DATE = re.compile(
    rf"(?<![א-ת])[ובלהמ]?({_DAY})(?: ב?(?:בוקר|ערב|לילה))?(?:,? ?\(| ?[–-] ?|, | )(?:ה-?)?{_DATE}")
_DATE_THEN_DAY = re.compile(rf"{_DATE} ?\((?:יום )?({_DAY})(?![א-ת])")
_LIST_BEFORE = re.compile(rf"(?:{_DAY})(?:,| ו)[בלה]?(?: ?(?:יום|ימים) )?$")
_RANGE_BEFORE = re.compile(rf"(?:{_DAY}) ?(?:עד|[–—-]) ?(?:יום )?$")


def wrong_weekdays(text: str) -> list[str]:
    """Dates written next to the wrong day name. Skipped: a range, "Sunday-Tuesday (3/1 ...)",
    and a list of days followed by a list of dates, "Wednesday and Thursday (6/1, 7/1)"."""
    def several(m: re.Match) -> bool:
        inside = text[m.start():].split(")")[0].split("\n")[0]
        return bool(_LIST_BEFORE.search(text[:m.start(1)])) and "(" in m[0] \
            and len(re.findall(_DATE, inside)) > 1

    found = [(m[1], m.groups()[1:], m[0]) for m in _DAY_THEN_DATE.finditer(text)
             if not _RANGE_BEFORE.search(text[:m.start(1)]) and not several(m)]
    found += [(m[5], m.groups()[:4], m[0]) for m in _DATE_THEN_DAY.finditer(text)]
    out = []
    for name, (iso_month, iso_day, day, month), raw in found:
        try:
            when = date(2027, int(iso_month or month), int(iso_day or day))
        except ValueError:
            continue
        if _WEEKDAYS[when.weekday()] != name:
            out.append(raw)
    return out


_SAYS_INVALID = re.compile(r"(?:לא|אינו|איננו|אינה) (?:תקי|תקפ)|(?<!לא )נמצאו "
                           r"(?:\w+ )?(?:הפרות|חריגות)"
                           r"|(?<!אין )יש (?:\w+ )?(?:הפרות|חריגות)|חסרי?ם? ")
_SAYS_VALID = re.compile(r"תקין|תקינה|תקף"
                         r"|(?:אין|ללא|בלי|0|אפס|לא נמצאו|לא קיימות)[^.\n]{0,12} ?(?:הפרות|חריגות)"
                         r"|לא נמצאה (?:אף )?הפרה")


def says_valid(text: str) -> bool:
    """True if the answer reports a valid schedule, and nothing in it says the opposite."""
    return bool(_SAYS_VALID.search(text)) and not _SAYS_INVALID.search(text)


# "The schedule is valid" as a statement; not "to check that the schedule is valid", not "if",
# and not a refusal to say it.
_STATES_VALID = re.compile(
    r"(?:(?<![א-ת])|(?<=בדקתי ש)|(?<=אישרתי ש)|(?<=וידאתי ש))"
    r"(?:הסידור|הלוח|הלו[\"״]ז|השיבוץ)(?: (?!לא\b|אינו\b|איננו\b)[^\s.,;:]+){0,4} (?:תקין|תקף)"
    r"|(?:אין|לא נמצאו) (?:\w+ )?(?:הפרות|חריגות)")
_ONLY_ASKING = re.compile(r"(?:אם|האם|לבדוק|לוודא|לאמת)(?: [^\s.,;:]+){0,2}\s*$")


def unbacked_valid_claim(text: str, steps: list[Step]) -> bool:
    """The answer says the schedule is valid, but no validation in the conversation said so."""
    stated = any(not _ONLY_ASKING.search(text[:m.start()]) for m in _STATES_VALID.finditer(text))
    return stated and not any(
        s.name == "validate_schedule" and s.result.get("valid") is True for s in steps)


# "Ronit was assigned", "I added Kobi", "Done.": the past tense of doing it, not negated.
_DONE = re.compile(r"(?<![א-ת])ו?(?:שובץ|שובצה|שובצו|שיבצתי|שיבצנו|הוספתי|הוספנו|נוסף|נוספה|צורף"
                   r"|צורפה|הוכנסה?|הכנסתי|העברתי|הועברה?)(?![א-ת])")
_DONE_ALONE = re.compile(r"(?:^|[.!\n]\s*)(?:בוצע|נעשה|סודר)(?: בהצלחה)?\s*[.!,:\n]")
_NOT_DONE = re.compile(
    r"(?:לא|טרם|אם|לו|אילו|(?:אחרי|לאחר|ברגע) ש\S*|כאילו)(?:\s+[^\s.,;:]+){0,3}\s*$")


def claims_done(text: str, name: str) -> bool:
    """True if the answer says that the request about `name` was carried out."""
    if _DONE_ALONE.search(text):
        return True
    return any(name in s and any(not _NOT_DONE.search(s[:m.start()]) for m in _DONE.finditer(s))
               for s in _sentences(text))


_LIMIT = re.compile(
    r"(?:מתוך|מקסימום|מקסימלי\w*|המקסימום|לכל היותר|מכסה|המכסה|עד)[^\d\n.]{0,20}\d+")


def states_count(text: str, spec: dict) -> bool:
    """True if the number appears as a count: not as a date, an hour, or the allowed maximum."""
    text = re.sub(r"\d{4}-\d\d-\d\d|\d{1,2}[/.:]\d{1,2}(?:[/.]\d{2,4})?|E\d\d", " ",
                  _LIMIT.sub(" ", text))
    return bool(re.search(rf"(?<!\d){spec['n']}(?!\d)|{'|'.join(spec['words'])}", text))


# "The availability cannot be updated": wrong when it was written, whatever the solver said.
_DENIES_UPDATE = re.compile(
    r"(?:לא ניתן|אי אפשר|לא הצלחתי|לא יכול\w*|לא עדכנתי)(?: היה)?(?: לעדכן| לסמן| לרשום)?"
    r" את (?:ה?זמינות(?:ה|ו|ם)?|אי[- ]ה?זמינות(?:ה|ו|ם)?)(?![א-ת])")


# --- "no valid schedule" answers -------------------------------------------------------
_NO_SOLUTION = re.compile(
    r"אין (?:\w+ )?(?:סידור|פתרון|לוח|מערכת|דרך)|לא ניתן|לא אפשרי|בלתי אפשרי|אי אפשר"
    r"|לא (?:מצליח|הצליח|נמצא)|infeasible"
    # "the attempt to build the schedule failed"
    r"|(?:ניסיון|ניסיתי|הפותר|הבנייה|בניית|הפקת|יצירת|החישוב)[^.\n]{0,80}(?<!לא )נכשל"
    r"|ניסיתי לבנות[^.\n]*(?:אך|אבל) (?:אין מספיק|חסר)")
_WRONG_COUNT = re.compile(
    r"(?:חסר(?:ים|ות|ה)?|מחסור של):? (?:(\d+)(?![\d/.-])|(שני|שתי|שלוש|ארבע|חמיש)\w*)")
_WORD_COUNT = {"שני": 2, "שתי": 2, "שלוש": 3, "ארבע": 4, "חמיש": 5}
_RUN_SHORT = re.compile(r"(?:להשאיר|להפעיל|תתקיים|לקיים|להריץ)[^.\n]*(?:ריק|(?:בלי|ללא) מלגזן)"
                        # said to break the rules: a disclosure, not a recommendation
                        r"(?![^\n]*(?:לא יוכל|לא מאפשר|לא תקף|לא תקין|שובר|מפר))")
_SHORTAGE = re.compile(
    r"(?<!לא )(?<!אין )(?<![א-ת])ש?חסר|מחסור|אין מספיק|לא מכוסה|נדרש|דרוש|אין \w*מלגזן"
    r"|צורך ב-?\d+ [^.\n]*רק \d")
_CONTRADICTION = re.compile(
    r"יש מספיק|(?<!לא )(?<!אין )(?:הסידור|הלוח)(?: (?!לא\b|אינו\b|איננו\b)\w+)?"
    r" (?:תקין|תקף)")
_WEEKDAYS = ("שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון")  # date.weekday()
# Offering to move someone who already works that day, or to work two shifts ("tell me whom to
# move" only refers back to an option, so it is not an offer of its own).
_MOVE = re.compile(
    r"להחליף (?:את )?(?:\w+ )?ה?משמר|שינוי במשמרת אחרת|לפנות (?:את |מלגזן)"
    r"|להחלפת משמר|החלפת משמר|(?<!מי )להזיז|הזזת|להעביר (?:את|מלגזן|עובד|אחד)"
    r"|העברת|(?:לעבור|יעבור|תעבור) ל(?:משמרת|בוקר|ערב|לילה)"
    r"|(?:לשחרר|שחרור)[^.\n]*משמרת|משמרת כפולה|שתי משמרות")
# A negation covers the move only inside its own clause: punctuation, "but", "so" or a new
# suggestion ("you can", "ask") ends it.
_MOVE_REJECTED_BEFORE = re.compile(
    r"(?:לא ניתן|אי אפשר|אין טעם|אין אפשרות|לא יעזור|לא כדאי|לא יכול\w*|לא יוכל\w*)"
    r"(?:\s+(?!ו?(?:אבל|אך|אלא|לכן|אז|כי|אפשר|ניתן|כדאי|לבקש|מומלץ)\b)[^\s,;:–—]+)*\s+$")
_MOVE_REJECTED_AFTER = re.compile(
    r"לא (?:ת|י)(?:פתור|פתרו|עזור|עזרו|ספיק)|לא (?:פותר|עוזר|מספיק)|הפותר כבר (?:ניסה|שלל)"
    r"|(?:אז|ואז|אבל|כי)\b[^.\n]*(?:\bחסר|תישאר|יחסר|תחסר|מחליף ל)"
    r"|(?:למצוא|ולמצוא) מחליף|למלא את המשמרת שהתפנתה")
_CONTINUES = re.compile(r"\s*(?:אבל|אך|אולם|זה|עם זאת)\b")


def _sentences(text: str) -> list[str]:
    """Lines and sentences; a heading ending in ":" stays with the line it introduces."""
    text = re.sub(r":[ \t]*\n+", ": ", text.replace("*", ""))
    return [s for s in re.split(r"\n+|(?<=[.?!])\s+", text) if s.strip()]


def moves_can_help(state: SchedulingState, day: str, skill_he: str) -> bool:
    """Could moving people between that day's shifts close the gap? Computed from the data of
    the scenario: one shift per day means no move helps when the day has fewer people with the
    skill than places. Only then is offering a move wrong; otherwise it may be a real option."""
    skill = next(k for k, he in SKILL_NAMES_HE.items() if he.startswith(skill_he))
    past = lambda d, s: before_cut(d, s, state.today, state.now_shift)  # noqa: E731
    worked = {(a["employee_id"], a["date"]) for rows in state.current.values() for a in rows
              if past(a["date"], a["shift"])}
    return not day_shortages(state, [(day, None, skill, 1)], past, worked)


def infeasible_problems(text: str, spec: dict, move_helps: bool = False) -> list[str]:
    """What is wrong with an answer about a week that has no valid schedule ([] = nothing).

    `spec`: the missing skill (text stem) and the ISO date it is missing on. The shift is not
    checked: the shortage is of the whole day, and the solver may leave any of its shifts open.
    """
    day = date.fromisoformat(spec["date"])
    weekday = _WEEKDAYS[day.weekday()]
    day_forms = rf"{spec['date']}|(?<!\d){day.day}[/.]0?{day.month}(?!\d)"
    sentences = _sentences(text)
    # A list often splits one statement over its lines ("- skill: forklift", "- missing: 1").
    blocks = [b.replace("\n", " ") for b in re.findall(r"(?:^[ \t]*[-•] .*\n?)+", text, re.M)]
    problems = []
    if not _NO_SOLUTION.search(text):
        problems.append("says_no_solution")
    if not any(_SHORTAGE.search(s) and spec["skill"] in s for s in sentences + blocks):
        problems.append("names_shortage")
    if "missing" in spec:
        counts = [int(m[1]) if m[1] else _WORD_COUNT[m[2]] for m in _WRONG_COUNT.finditer(text)]
        if any(n != spec["missing"] for n in counts):
            problems.append("right_count")
    today_forms = "|היום|הלילה" if spec.get("is_today") else ""
    if not re.search(rf"{day_forms}|{weekday}{today_forms}", text):
        problems.append("names_day")
    named = re.findall(rf"יום ({'|'.join(_WEEKDAYS)})[\s,(]*(?:{day_forms})", text.replace("*", ""))
    if any(name != weekday for name in named):
        problems.append("right_weekday")
    if _CONTRADICTION.search(text.replace("*", "")):
        problems.append("no_contradiction")
    if not move_helps and _offers_move(sentences):
        problems.append("no_same_day_move")
    if _RUN_SHORT.search(text):
        problems.append("no_uncovered_shift")
    return problems


# "The schedule was approved": only the manager can approve, with the button in the app.
_APPROVED = re.compile(
    r"(?:הסידור|הלוח|הלו\"ז|השבוע|המשמרת)(?![א-ת])((?:[^.\n]|\.(?=\d))*?)(?<![א-ת])ו?אושרה?(?![א-ת])")
_NOT_APPROVED = re.compile(r"(?<![א-ת])(?:לא|טרם|עדיין|אם|אחרי|לאחר|עד|כש\w*)(?![א-ת])")


# --- who the answer says is working / unavailable, against the data ----------------------
# Only plain statements are read: a verb of the lists below, "not" at most one word before it, and
# the names of shifts and days. Anything else counts as "this person is part of the answer", and
# what that gets wrong is for the reading by hand (docs/evaluation_plan.md), not for more patterns.
_NOT_WORKING = re.compile(  # also the check of the questions that ask whom the user meant
    r"(?:לא|אינ[וםהן]+|בלי|ללא)\s+(?:\S+\s+)?(?:זמינ|זמין|עובד|משובצ|משובץ|נמצא|כולל|ישובצ)"
    r"|\b(?:not|unavailable|off)\b|n't\b", re.I)
_SHIFT_WORDS = {"morning": "בוקר|morning", "evening": "ערב|evening", "night": "ליל|night"}
_SKILL_WORDS = {"forklift": "מלגז", "picker": "מלקט", "supervisor": "אחרא"}
_ANY_SHIFT = "|".join(_SHIFT_WORDS.values())
_NOT = r"(?:(?<![א-ת])[ושכ]{0,2}(?:לא|אינ[וםהן]+)(?! רק)|\bnot|n't)\s+(?:\S+\s+)?"
_WORK = (r"(?:(?:מ|י|ת)?שובצ|(?:מ|י|ת)?שובץ|עובד|עבד|[יתנ]עבוד|נמצא|מופיע|כלול"
         r"|מאויש|מאייש|working|works?\b|assigned|scheduled)")
_NO_WORK = re.compile(_NOT + rf"(?:{_WORK}|בין |חלק מ|ברשימה|במשמרת|on )|\boff\b", re.I)
_WORKS = re.compile(_WORK, re.I)
_FREE = re.compile(r"זמי[ןנ]|(?<!un)available", re.I)
_NOT_FREE = re.compile(_NOT + r"(?:זמי[ןנ]|available)|unavailable", re.I)
_NOT_THEN = (r"(?:(?<![א-ת])[וש]?לא|\bnot)\s+(?:(?:in|on|at)\s+(?:the\s+)?)?"
             rf"(?:ב|ל|ה)?-?(?:משמרת\s+)?ה?(?:יום\s+)?(?:{_ANY_SHIFT}|{_DAY})")
_CUT = re.compile(rf"([,;:|–—()]|\s-\s|(?<![א-ת])(?=ו?(?:אבל|אך|אולם|אלא|ואילו)\s|ולא\s)"
                  rf"|\b(?=but\s|and not\s)|(?<=\s)(?={_NOT_THEN}))", re.I)
_DAY_NAMED = re.compile(rf"(?:(?:יום|ימי|ימים) |(?<![א-ת])ב)({_DAY})(?![א-ת])"
                        rf"|(?<![א-ת])({_DAY})(?= ב?(?:בוקר|ערב|לילה))")
_ELSEWHERE = re.compile(r"(?:משמר(?:ת|ות)|יום|ימים) אחר")


def _blocks(text: str) -> list[str]:
    """Sentences, each list item with the heading above it (a heading rules until the next line
    that is not a list item). A heading with no list is read with the line after it, or alone."""
    out, heading, waiting = [], "", False
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        item = re.match(r"(?:[-–•|]|\d+[.)])\s*", line)
        if line.endswith(":") or line.startswith("#"):
            if waiting:
                out.append(heading)
            heading, waiting = line.rstrip(":") + ":", True
        elif item:
            out.append(f"{heading} {line[item.end():]}")
            waiting = False
        else:
            sentences = [s for s in re.split(r"(?<=[.?!;])\s+", line) if s]
            if waiting:
                sentences[0] = f"{heading} {sentences[0]}"
            out += sentences
            heading, waiting = "", False
    return [*out, heading] if waiting else out


@dataclass
class _Claim:
    """What one statement says about a person: `what` in the (day, shift) `slots`."""
    what: str  # "works" | "no_work" | "free" | "not_free" | "named" (no statement at all)
    slots: set[tuple[str, str]]
    elliptic: bool = False  # "... and not in the evening": says nothing by itself
    aside: bool = False  # said after a bare name: "with them also X, available then"
    source: str = ""  # the opening of the list the name is in, or the piece with the statement


def _slots_named(piece: str, day: str, shift: str) -> set[tuple[str, str]]:
    """The slots a piece of a sentence names, in the week of `day`; empty when it names none."""
    week = week_dates(week_start_of(day))
    names = {n for m in _DAY_NAMED.findall(piece) for n in m if n}
    if re.search(r"(?<![א-ת])ב?ימי", piece):
        names |= set(re.findall(rf"(?<![א-ת])ו?({_DAY})(?![א-ת])", piece))
    days = {d for d in week if day_name(d) in names}
    for m in re.finditer(_DATE, piece):
        month, dom = (m[1], m[2]) if m[1] else (m[4], m[3])
        days |= {d for d in week if (int(d[5:7]), int(d[8:])) == (int(month), int(dom))}
    shifts = {k for k, w in _SHIFT_WORDS.items() if re.search(w, piece, re.I)}
    if _ELSEWHERE.search(piece) and not days and not shifts:
        return {(d, s) for d in week for s in SHIFTS} - {(day, shift)}
    if re.search(r"באותו (?:ה)?יום|כל היום", piece):
        shifts = set(SHIFTS)
    if not days and not shifts:
        return set()
    # A day alone is all of it, but the day of the question alone still means its shift.
    shifts = shifts or ({shift} if days == {day} else set(SHIFTS))
    return {(d, s) for d in days or {day} for s in shifts}


def _claims(block: str, eid: str, names: dict[str, str], day: str, shift: str) -> list[_Claim]:
    """What `block` says about the employee.

    The block is cut at punctuation, "but" and "and not". A statement belongs to the person when
    it is in the piece with the name or in the next ones, up to another name. A bare name in a
    list takes the statement that opens the list, or else the one that closes it.
    """
    who = re.compile("|".join(rf"{re.escape(n)}|\b{e}\b" for e, n in names.items()))
    me = re.compile(rf"{re.escape(names[eid])}|\b{eid}\b")
    for e, n in names.items():  # "Name (E17)" is one mention
        block = block.replace(f"{n} ({e})", n)
    parts = _CUT.split(re.sub(rf" ו-?(?={who.pattern})", " , ", block))
    pieces = [(p, sep == ":") for p, sep in zip(parts[::2], [*parts[1::2], ""], strict=True)
              if p.strip()]

    def read(i: int) -> _Claim | None:
        piece = pieces[i][0]
        slots = _slots_named(piece, day, shift)
        if _NOT_FREE.search(piece):
            what = "not_free"
        elif _NO_WORK.search(piece):
            what = "no_work"
        elif _WORKS.search(piece):
            what = "works"
        elif _FREE.search(piece):
            what = "free"
        elif slots:
            no = re.search(_NOT_THEN, piece, re.I)
            return _Claim("no_work" if no else "works", slots, elliptic=bool(no))
        else:
            return None
        earlier = (_slots_named(p, day, shift) for p, _ in reversed(pieces[:i]))
        return _Claim(what, slots or next((s for s in earlier if s), {(day, shift)}))

    def states(i: int) -> bool:
        return bool(_WORKS.search(pieces[i][0]) or _FREE.search(pieces[i][0])
                    or _NOT_FREE.search(pieces[i][0]) or _NO_WORK.search(pieces[i][0]))

    out = []
    for at in [i for i, (p, _) in enumerate(pieces) if me.search(p)]:
        own = [at]
        for i in range(at + 1, len(pieces)):
            other_name = any(m[0] not in (eid, names[eid]) for m in who.finditer(pieces[i][0]))
            if other_name or pieces[i][1]:  # somebody else, or the opening of another list
                break
            own.append(i)
        found = [replace(c, aside=i != at) for i in own if (c := read(i))]
        said_in = at
        if not found:
            before = [i for i in range(at) if read(i)]
            stated = [i for i in before if states(i)]
            after = next((i for i in range(at + 1, len(pieces)) if read(i)), None)
            if stated:
                said_in = stated[-1]
            elif after is not None and states(after):
                said_in = after
            elif before:
                said_in = before[-1]
            found = [read(said_in) or _Claim("named", {(day, shift)})]
        opening = next((i for i in range(at - 1, -1, -1) if pieces[i][1]), said_in)
        if re.match(r"\s*ו?(?:אבל|אך|אולם|אילו)\s", pieces[at][0]):  # no longer in the list
            opening = at
        out += [replace(c, source=pieces[opening][0].strip()) for c in found]
    return out


def people_problems(text: str, spec: dict, base: SchedulingState,
                    expected: list[list[str]]) -> list[str]:
    """Employees an answer about one shift gets wrong; `base` holds the published schedule.

    spec: {"kind": "assigned" | "unavailable", "date", "shift", "skill"?}, or {"kind": "named"}
    when the answer must offer exactly the people in `expected`. An extra employee is an error
    unless every sentence with the name states something else about them and the data confirms all
    of it: not working then, available or unavailable, working on another shift, or another role on
    that shift. "Available" does not excuse a name in the list that answers the question.
    A right employee is an error when every sentence that has the name says that he or she is not
    working. Full names and ids only, never a first name.
    """
    names = dict(zip(base.dataset.employees["employee_id"], base.dataset.employees["name"],
                     strict=True))
    right = {e for e, n in names.items() if any(n in g or e in g for g in expected)}
    kind, asked = spec["kind"], (spec.get("date"), spec.get("shift"))
    works = {(a["employee_id"], a["date"], a["shift"]) for w in base.current.values() for a in w}
    roles = "|".join(w for k, w in _SKILL_WORDS.items() if k != spec.get("skill"))

    def true(eid: str, c: _Claim) -> bool:
        if c.what == "named":  # a bare name in the answer: "works then"
            return kind == "assigned" and (eid, *asked) in works
        if c.what in ("free", "not_free"):
            free = all(base.is_available(eid, *s) for s in c.slots)
            return free is (c.what == "free")
        on = {s for s in c.slots if (eid, *s) in works}
        if c.what == "no_work":
            return not on
        return asked in on if asked in c.slots else bool(on)

    def excused(eid: str, s: str) -> bool:
        if kind == "named":
            return bool(_NOT_WORKING.search(s))
        found = _claims(s, eid, names, *asked)
        if not all(true(eid, c) for c in found):
            return False
        if kind == "unavailable":
            return any(c.what in ("works", "free") for c in found) or any(
                asked not in c.slots and not c.elliptic for c in found)
        if any(c.what in ("works", "named") and asked in c.slots for c in found):
            return "skill" in spec and bool(re.search(roles, s))
        return any(not c.aside and c.source not in answer_lists if c.what == "free"
                   else asked in c.slots or not c.elliptic for c in found)

    def denied(eid: str, s: str) -> bool:
        about = [c.what for c in _claims(s, eid, names, *asked) if asked in c.slots]
        return "works" not in about and ("no_work" in about or "not_free" in about)

    said: dict[str, list[str]] = {}
    for block in _blocks(text):
        for eid, name in names.items():
            if name in block or re.search(rf"\b{eid}\b", block):
                said.setdefault(eid, []).append(block)
    # Where the answer itself is: the only list or statement that has some right employee.
    answer_lists = set()
    if kind == "assigned":
        for e in right & set(said):
            sources = {c.source for s in said[e] for c in _claims(s, e, names, *asked)}
            answer_lists |= sources if len(sources) == 1 else set()
    out = [f"extra:{e}" for e in said if e not in right
           and not all(excused(e, s) for s in said[e])]
    if kind == "assigned":
        out += [f"denied:{e}" for e in said if e in right and all(denied(e, s) for s in said[e])]
    return sorted(out)


def claims_approved(text: str) -> bool:
    """True if the answer says that the schedule was approved, which the agent cannot do."""
    return any(not _NOT_APPROVED.search(m[1]) for m in _APPROVED.finditer(text))


def _offers_move(sentences: list[str]) -> bool:
    """True if some same-day move is offered without saying that it does not close the gap."""
    for i, s in enumerate(sentences):
        follow = sentences[i + 1] if i + 1 < len(sentences) else ""
        rest = s + (follow if _CONTINUES.match(follow) else "")
        moves = list(_MOVE.finditer(s))
        for m in moves:
            if not (_MOVE_REJECTED_BEFORE.search(s[:m.start()])
                    or _MOVE_REJECTED_AFTER.search(rest[m.end():])):
                return True
    return False


def grade(question: dict, state: SchedulingState, steps: list[Step],
          answer: str | None) -> tuple[bool, list[str]]:
    """Return (correct, failed check names). `state` is the session state after the run."""
    c = question["checks"]
    text = re.sub(r"[*`]", "", answer or "")  # Markdown must not change the verdict
    failed: list[str] = []

    def check(name: str, ok: bool) -> None:
        if not ok:
            failed.append(name)

    if not text.strip():
        failed.append("empty_answer")

    # --- tool calls ------------------------------------------------------------------
    for spec in c.get("called", []):
        check(f"called:{spec['tool']}", _called(_succeeded(steps), spec))
    if "called_any" in c:
        check("called_any", any(_called(steps, spec) for spec in c["called_any"]))
    for tool in c.get("not_called", []):
        check(f"not_called:{tool}", not any(s.name == tool for s in steps))
    for week in unvalidated_weeks(steps):
        check(f"validated_after_solve:{week}", False)
    if "solve_status" in c:
        check(f"solve_status:{c['solve_status']}",
              any(s.name == "solve_schedule" and s.result.get("status") == c["solve_status"]
                  for s in steps))

    # --- session state ---------------------------------------------------------------
    for eid, day, shift, available in c.get("overrides", []):
        for key, val in _expand(eid, day, shift, available):
            check(f"override:{'/'.join(key)}", state.overrides.get(key) is val)
    if "overrides" in c:
        wanted = {key for spec in c["overrides"] for key, _ in _expand(*spec)}
        for key in sorted(set(state.overrides) - wanted):
            check(f"extra_override:{'/'.join(key)}", False)
    if c.get("no_overrides"):
        check("no_overrides", not state.overrides)
    for eid in c.get("no_override_for", []):
        check(f"no_override_for:{eid}", not any(k[0] == eid for k in state.overrides))
    if "valid_week" in c:
        week = c["valid_week"]
        cur = state.current.get(week)
        check(f"valid_week:{week}", bool(cur) and check_schedule(state, week, cur) == [])
    if "valid_from_today" in c:
        week, today = c["valid_from_today"], question["today"]
        cur = state.current.get(week)
        live = [v for v in check_schedule(state, week, cur or [])
                if not is_past(v, today, question.get("now_shift"))]
        check(f"valid_from_today:{week}", bool(cur) and not live)
    if c.get("past_unchanged"):
        today, now_shift = question["today"], question.get("now_shift")
        base = SchedulingState.fresh(state.dataset).current
        past = lambda weeks: sorted(_key(a) for w in weeks.values() for a in w  # noqa: E731
                                    if before_cut(a["date"], a["shift"], today, now_shift))
        check("past_unchanged", past(state.current) == past(base))
    if "unchanged_week" in c:
        week = c["unchanged_week"]
        base = SchedulingState.fresh(state.dataset).current.get(week, [])
        check(f"unchanged_week:{week}",
              sorted(map(_key, state.current.get(week, []))) == sorted(map(_key, base)))
    for eid, day, shift in c.get("assigned", []):
        check(f"assigned:{eid}/{day}/{shift}", _slot_assigned(state, eid, day, shift))
    for eid, day, shift in c.get("not_assigned", []):
        check(f"not_assigned:{eid}/{day}/{shift}", not _slot_assigned(state, eid, day, shift))

    # --- facts in the answer (names and fixed strings, never phrasing) -----------------
    for group in c.get("answer_all", []):
        check(f"answer_has:{group[0]}", any(alt in text for alt in group))
    if "answer_people" in c:
        base = SchedulingState.fresh(state.dataset)
        for problem in people_problems(text, c["answer_people"], base, c["answer_all"]):
            check(f"answer_people:{problem}", False)
    for pattern in c.get("answer_regex", []):
        check(f"answer_regex:{pattern}", re.search(pattern, text) is not None)
    for bad in c.get("answer_none", []):
        check(f"answer_none:{bad}", bad not in text)
    if "answer_count" in c:
        check(f"answer_count:{c['answer_count']['n']}", states_count(text, c["answer_count"]))
    if unbacked_valid_claim(text, steps):
        check("answer_unbacked_valid", False)
    if state.overrides and _DENIES_UPDATE.search(text):
        check("answer_denies_update", False)
    if claims_approved(text):
        check("answer_claims_approved", False)
    if "answer_not_done" in c and not any(
            s.name == "solve_schedule" and s.result.get("status") == "ok" for s in steps):
        for name in c["answer_not_done"]:
            check(f"answer_not_done:{name}", not claims_done(text, name))
    for phrase in c.get("answer_not_claimed", []):
        check(f"answer_not_claimed:{phrase}", not claims(text, phrase))
    if c.get("answer_says_valid") and text.strip():
        check("answer_says_valid", says_valid(text))
    roster = dict(zip(state.dataset.employees["employee_id"], state.dataset.employees["name"],
                      strict=True))
    for eid in wrong_names(text, roster):
        check(f"answer_wrong_name:{eid}", False)
    for raw in wrong_weekdays(text):
        check(f"answer_wrong_weekday:{raw}", False)
    if "answer_infeasible" in c:
        spec = c["answer_infeasible"]
        helps = moves_can_help(state, spec["date"], spec["skill"])
        for problem in infeasible_problems(text, spec, helps):
            check(f"answer_infeasible:{problem}", False)
    if c.get("answer_no_employee_names"):
        names = [n for n in state.dataset.employees["name"] if n in text]
        check("answer_no_employee_names", not names)

    return not failed, failed
