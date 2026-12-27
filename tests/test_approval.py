"""Approving and saving: only a legal schedule the manager saw (red-team findings 1, 7, 8).

The app tests drive the real app.py with Streamlit's AppTest and a scripted model. Everything
is written to pytest's tmp_path, never to the real data/runtime/.
"""

import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from streamlit.testing.v1 import AppTest

import agent.config
from tools.availability import update_availability
from tools.data import week_dates
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import check_schedule

W1, W2 = "2027-01-03", "2027-01-10"
SAT = week_dates(W1)[-1]
APP = str(Path(__file__).resolve().parent.parent / "app.py")


def cross_week_state():
    """Next week built on an unapproved change of this week: someone who works Saturday night in
    the approved schedule was moved off it, and now works the Sunday morning after it."""
    base = SchedulingState.fresh()
    nights = [a["employee_id"] for a in base.current[W1]
              if a["date"] == SAT and a["shift"] == "night"]
    for eid in nights:
        s = SchedulingState.fresh()
        if not s.is_available(eid, W2, "morning"):
            s.overrides[eid, W2, "morning"] = True
        update_availability(s, eid, SAT, False)
        if solve_schedule(s, W1)["status"] != "ok":
            continue
        pin = {"employee_id": eid, "date": W2, "shift": "morning"}
        if solve_schedule(s, W2, pins=[pin])["status"] == "ok":
            return s
    raise AssertionError("no such case in the data")


def stored_violations(runtime):
    s = SchedulingState.resume(runtime_dir=runtime)
    return [v for w in (W1, W2) if s.current.get(w) for v in check_schedule(s, w, s.current[w])]


def test_a_week_that_depends_on_an_unapproved_change_is_not_saved_alone(tmp_path):
    s = cross_week_state()
    result = s.approve([W2], out_dir=tmp_path)
    assert result["violations"][0]["rule"] == "rest_after_night"
    assert list(tmp_path.glob("*")) == [] and W2 not in s.loaded


@pytest.mark.parametrize("order", [[[W1, W2]], [[W1], [W2]]])
def test_both_weeks_together_or_in_order_are_legal(tmp_path, order):
    s = cross_week_state()
    for weeks in order:
        assert "saved" in s.approve(weeks, out_dir=tmp_path)
    assert stored_violations(tmp_path) == []
    assert s.is_approved(W1) and s.is_approved(W2)


def test_is_approved_follows_schedule_and_availability(tmp_path):
    s = SchedulingState.fresh()
    assert s.is_approved(W1)
    update_availability(s, "E19", "2027-01-06", False)
    assert not s.is_approved(W1)
    solve_schedule(s, W1)
    s.approve([W1], out_dir=tmp_path)
    assert s.is_approved(W1)
    again = SchedulingState.resume(runtime_dir=tmp_path)
    assert again.is_approved(W1)


# ---- the app itself --------------------------------------------------------------------------

def call(name, **args):
    return NS(id="c", function=NS(name=name, arguments=json.dumps(args)), model_extra={})


def tools_reply(*calls):
    return NS(choices=[NS(message=NS(content="", tool_calls=list(calls)))])


def text_reply(text):
    return NS(choices=[NS(message=NS(content=text, tool_calls=None))])


class ScriptedClient:
    def __init__(self):
        self.replies = []
        self.chat = NS(completions=self)

    def create(self, **_):
        reply = self.replies.pop(0)
        reply = reply() if callable(reply) else reply
        if isinstance(reply, BaseException):
            raise reply
        return reply


@pytest.fixture
def client(tmp_path, monkeypatch):
    fake = ScriptedClient()
    monkeypatch.setattr(agent.config, "make_client", lambda choice: fake)
    saved, resumed = SchedulingState.save_confirmed, SchedulingState.resume.__func__
    monkeypatch.setattr(SchedulingState, "save_confirmed",
                        lambda self, week, out_dir=None: saved(self, week, tmp_path))
    monkeypatch.setattr(SchedulingState, "resume",
                        classmethod(lambda cls, *a, **k: resumed(cls, runtime_dir=tmp_path)))
    return fake


def open_app():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception, at.exception
    return at


def button(at, start="אשר"):
    return next(b for b in at.button if b.label.startswith(start))


def ask(at, client, text, *replies):
    client.replies = list(replies)
    at.chat_input[0].set_value(text).run()
    assert not at.exception, at.exception
    return at


CHANGE = (tools_reply(call("update_availability", employee="E19", date="2027-01-06",
                           available=False),
                      call("solve_schedule", week_start=W1),
                      call("validate_schedule", week_start=W1)), text_reply("עודכן."))


def test_the_saved_message_goes_away_when_the_schedule_changes(client, tmp_path):
    at = ask(open_app(), client, "E19 לא יכול", *CHANGE)
    button(at).click().run()
    assert len(list(tmp_path.glob("*.json"))) == 1
    assert any("נשמר בקובץ" in s.value for s in at.success) and button(at).disabled
    ask(at, client, "עוד שינוי", tools_reply(
        call("update_availability", employee="E16", date="2027-01-07", available=False),
        call("solve_schedule", week_start=W1)), text_reply("עודכן."))
    assert not any("נשמר בקובץ" in s.value for s in at.success)
    assert not button(at).disabled


def test_buttons_are_locked_and_state_is_untouched_while_the_agent_works(client, tmp_path):
    seen = {}
    at = open_app()
    shown = at.session_state.state.current[W1]

    def middle():  # the schedule was already rebuilt by the tools; the answer is not here yet
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        seen["same"] = get_script_run_ctx().session_state["state"].current[W1] == shown
        return text_reply("עודכן.")

    ask(at, client, "E19 לא יכול", CHANGE[0], middle)
    assert seen == {"same": True}
    assert at.session_state.state.current[W1] != shown  # taken over when the answer is complete


def test_a_click_during_the_run_approves_nothing_new(client, tmp_path):
    from streamlit.proto.WidgetStates_pb2 import WidgetStates
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    from streamlit.runtime.scriptrunner_utils.script_requests import RerunData

    at = open_app()
    shown = at.session_state.state.current[W1]
    approve_id = button(at).id

    def click_now():
        ctx, ws = get_script_run_ctx(), WidgetStates()
        ws.CopyFrom(at._tree.get_widget_states())
        w = next((w for w in ws.widgets if w.id == approve_id), None) or ws.widgets.add()
        w.id, w.trigger_value = approve_id, True
        ctx.script_requests.request_rerun(RerunData(widget_states=ws))
        return tools_reply(call("validate_schedule", week_start=W1))

    ask(at, client, "E19 לא יכול", CHANGE[0], click_now, text_reply("עודכן."))
    saved = [json.loads(p.read_text())["assignments"] for p in tmp_path.glob("*.json")]
    assert all(rows == shown for rows in saved)
    assert at.session_state.state.current[W1] == shown


def test_a_provider_error_in_the_middle_changes_nothing(client):
    at = open_app()
    shown = at.session_state.state.current[W1]
    ask(at, client, "E19 לא יכול", CHANGE[0], RuntimeError("boom"))
    assert at.session_state.state.current[W1] == shown
    assert at.session_state.state.overrides == {}


def test_approving_refuses_a_schedule_that_changed_since_it_was_shown(client, tmp_path):
    at = open_app()
    update_availability(at.session_state.state, "E19", "2027-01-06", False)
    solve_schedule(at.session_state.state, W1)
    button(at).click().run()
    assert list(tmp_path.glob("*.json")) == []


def test_the_app_offers_to_approve_both_weeks(client, tmp_path):
    at = open_app()
    at.session_state.state = cross_week_state()
    at.session_state.week_request = W2
    at.run()
    assert button(at).label == "אשר את השבועות יחד"
    button(at).click().run()
    assert len(list(tmp_path.glob("*.json"))) == 2 and stored_violations(tmp_path) == []


def test_a_past_absence_does_not_block_approval(client, tmp_path):
    at = open_app()
    state = at.session_state.state
    state.today = "2027-01-06"
    a = next(a for a in state.current[W1] if a["date"] == W1)
    update_availability(state, a["employee_id"], W1, False)
    at.run()
    assert not button(at).disabled


# ---- a schedule that broke a rule is never shown as the schedule (guidelines, project 5) ------

RT09 = [("דנה כהן", "2027-01-08")]
RT19 = [(e, "2027-01-04") for e in ("E03", "E08", "E12", "E16", "E19")]


def shown_people(at):
    """How many assignments the page draws, in either view."""
    html = "".join(h.proto.body for h in at.get("html"))
    return (len(re.findall(r'class="slot[^"]* on skill-', html))
            + len(re.findall(r'class="person p-', html)) + len(re.findall(r'<b class="on ', html)))


def can_approve(at):
    return any(b.label.startswith("אשר") and not b.disabled for b in at.button)


@pytest.mark.parametrize("absences", [RT09, RT19], ids=["RT09", "RT19"])
def test_no_solution_hides_the_old_schedule_until_there_is_a_legal_one(client, absences):
    at = open_app()
    assert shown_people(at) and can_approve(at)
    assert len(at.get("download_button")) == 1
    before = at.session_state.state.current[W1]
    ask(at, client, "לא יכולים", tools_reply(
        *[call("update_availability", employee=e, date=d, available=False) for e, d in absences],
        call("solve_schedule", week_start=W1)), text_reply("אין פתרון."))
    state = at.session_state.state
    assert state.overrides and state.current[W1] == before  # the update and the old one are kept
    for view in ("employee", "shift"):
        at.session_state.board_view = view
        at.run()
        assert not at.exception and shown_people(at) == 0
        assert at.get("download_button") == [] and not can_approve(at)
        assert any("לא חוקי" in (e.proto.title or "") for e in at.error)
    at.session_state.week_request = W2  # another week and back
    at.run()
    at.session_state.week_request = W1
    at.run()
    assert shown_people(at) == 0

    # The absence is cancelled, and one other small change is made: legal, new, not approved.
    ask(at, client, "חזרו", tools_reply(
        *[call("update_availability", employee=e, date=d, available=True) for e, d in absences],
        call("update_availability", employee="E10", date="2027-01-06", available=False),
        call("solve_schedule", week_start=W1)), text_reply("עודכן."))
    assert shown_people(at) and can_approve(at) and len(at.get("download_button")) == 1


def test_undo_after_no_solution_shows_the_approved_schedule_again(client):
    at = open_app()
    before = at.session_state.state.current[W1]
    ask(at, client, "לא יכולה", tools_reply(
        call("update_availability", employee="E01", date="2027-01-08", available=False),
        call("solve_schedule", week_start=W1)), text_reply("אין פתרון."))
    assert shown_people(at) == 0
    ask(at, client, "בטל", tools_reply(
        call("update_availability", employee="E01", date="2027-01-08", available=True),
        call("solve_schedule", week_start=W1, restore_approved=True)), text_reply("חזר."))
    assert shown_people(at) and at.session_state.state.is_approved(W1)
    assert sorted(map(str, at.session_state.state.current[W1])) == sorted(map(str, before))
