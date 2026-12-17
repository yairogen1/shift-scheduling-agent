"""Streamlit UI. All reasoning goes through agent.loop.run_agent; this file only renders.

    streamlit run app.py

Look and feel: colors and fonts live in .streamlit/config.toml. The CSS below only does what
the theme cannot: right-to-left layout, the schedule board, and motion.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import date

import streamlit as st

from agent.config import MissingKeyError, get_api_key, load_config, make_client
from agent.loop import run_agent
from agent.prompt import build_system_prompt
from tools.state import SchedulingState
from tools.validate import validate_schedule
from ui.schedule_view import schedule_csv, schedule_html, step_summary, violation_text

SUGGESTIONS = {
    ":material/search: מי עובד בשלישי בבוקר?": "מי עובד ביום שלישי בבוקר השבוע?",
    ":material/event_busy: דנה לא יכולה בשני הבא":
        "דנה כהן לא יכולה לעבוד ביום שני הבא. תעדכן את הסידור.",
    ":material/sick: יוסי חולה מחר": "יוסי חולה מחר, מי יחליף אותו?",
    ":material/calendar_add_on: סידור לשבוע הבא": "בנה סידור לשבוע הבא ובדוק שאין הפרות.",
    ":material/forklift: דנה לא בשישי הבא": "תבטל את דנה ביום שישי הבא ותבנה סידור מחדש.",
}
AVATARS = {"user": ":material/person:", "assistant": ":material/smart_toy:"}

STYLE = """
<style>
/* Right-to-left: the whole app reads in Hebrew. Code and ids stay left-to-right. */
/* On wide screens the whole app flips (sidebar on the right). On phones only the content
   flips: flipping .stApp there pulls the off-canvas sidebar into view. */
[data-testid="stMain"], [data-testid="stSidebarUserContent"], [data-testid="stToast"] {
  direction: rtl; }
@media (min-width: 768px) { .stApp { direction: rtl; } }
.stApp textarea, .stApp input { direction: rtl; text-align: right; }
.stApp pre, .stApp code { direction: ltr; text-align: left; }

/* Masthead: a slowly moving hazard stripe, like floor tape in the warehouse. */
.masthead { margin: -0.5rem 0 0.25rem; }
.hazard { height: 10px; border-radius: 2px;
  background: repeating-linear-gradient(-45deg, #16181B 0 14px, #F2B544 14px 28px);
  background-size: 39.6px 39.6px; animation: hazard 2.4s linear infinite; }
.kicker { margin-top: .6rem; font-family: 'JetBrains Mono', monospace; font-size: .72rem;
  letter-spacing: .14em; color: #6B6F76; direction: ltr; text-align: right; }
.kicker b { color: #B45309; }
@keyframes hazard { to { background-position: 39.6px 0; } }

/* The weekly board. */
.board-wrap { overflow-x: auto; }
.board { width: 100%; border-collapse: separate; border-spacing: 3px; font-size: .76rem;
  table-layout: fixed; min-width: 720px; }
.board col.c-shift { width: 1.9rem; } .board col.c-role { width: 5.6rem; }
.board thead th { background: #16181B; color: #F3F1EC; padding: 7px 4px; font-weight: 600;
  border-radius: 3px; white-space: nowrap; }
.board thead th:empty { background: none; }
.board th.shift { background: #16181B; color: #F2B544; writing-mode: vertical-rl;
  font-family: 'Secular One', sans-serif; font-size: .95rem; letter-spacing: .08em;
  border-radius: 3px; width: 1.8rem; }
.board th.role { background: #E7E3D9; color: #16181B; font-weight: 600; padding: 4px 8px;
  white-space: nowrap; text-align: right; border-radius: 3px; }
.board td { --bg: #fff; --edge: #999; vertical-align: top; padding: 5px 7px; color: #16181B;
  background: var(--bg); border-inline-start: 3px solid var(--edge); border-radius: 2px;
  animation: cell-in .55s cubic-bezier(.2,.7,.2,1) both; animation-delay: calc(var(--i) * 55ms); }
.board tr.group-start > * { box-shadow: inset 0 2px 0 #16181B; }
.board .skill-forklift { --bg: #F8E3C8; --edge: #B45309; }
.board .skill-picker { --bg: #DDE8D5; --edge: #2F6B3A; }
.board .skill-supervisor { --bg: #D9E3EE; --edge: #2B5A8A; }
.board .person { display: block; line-height: 1.3; margin-bottom: 2px; }
.board .person code { display: block; font-size: .62rem; color: #6B6F76; background: none;
  padding: 0; }
.board .empty { color: #6B6F76; }
.board td.changed { --bg: #FFE29A; --edge: #16181B; font-weight: 600;
  animation: cell-in .55s cubic-bezier(.2,.7,.2,1) both, pulse 1.3s ease-out 3;
  animation-delay: calc(var(--i) * 55ms), calc(.6s + var(--i) * 55ms); }
@keyframes cell-in { from { opacity: 0; transform: translateY(8px) scale(.98); }
  to { opacity: 1; transform: none; } }
@keyframes pulse { from { box-shadow: 0 0 0 0 rgba(180,83,9,.65); }
  to { box-shadow: 0 0 0 9px rgba(180,83,9,0); } }
.legend { display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .5rem; font-size: .75rem; }
.legend span { padding: 2px 9px; border-radius: 2px; color: #16181B;
  border-inline-start: 3px solid var(--edge); background: var(--bg); }

/* Chat messages and the status badge slide in once, when they first appear. */
[class*="st-key-msg_"] { animation: msg-in .45s ease-out both; }
.st-key-validity { animation: pop .5s cubic-bezier(.3,1.6,.5,1) both; }
@keyframes msg-in { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; } }
@keyframes pop { from { opacity: 0; transform: scale(.85); } to { opacity: 1; transform: none; } }

@media (prefers-reduced-motion: reduce) {
  .hazard, .board td, [class*="st-key-msg_"], .st-key-validity { animation: none !important; }
}
</style>
"""

LEGEND = (
    '<div class="legend">'
    '<span style="--bg:#F8E3C8;--edge:#B45309">מלגזן</span>'
    '<span style="--bg:#DDE8D5;--edge:#2F6B3A">מלקט</span>'
    '<span style="--bg:#D9E3EE;--edge:#2B5A8A">אחראי משמרת</span>'
    '<span style="--bg:#FFE29A;--edge:#16181B"><b>שונה בבנייה האחרונה</b></span>'
    "</div>"
)


@st.cache_resource
def _config():
    return load_config()


def _week_label(week: str) -> str:
    d = date.fromisoformat(week)
    return f"שבוע {d.day}/{d.month}"


def _new_chat() -> None:
    st.session_state.state = SchedulingState.fresh()
    st.session_state.state.today = _config().today  # days before today stay as they are
    st.session_state.history = []  # text-only turns sent to the model
    st.session_state.log = []  # what the UI shows
    st.session_state.saved_path = None


def _sidebar(cfg):
    with st.sidebar:
        st.subheader("מוקד שיבוץ", icon=":material/warehouse:")
        st.caption("סוכן עם 4 כלים: קריאת סידור, עדכון זמינות, פותר אופטימיזציה ובדיקת חוקים.")
        labels = [m.label for m in cfg.models]
        has_key = {m.label: bool(get_api_key(m)) for m in cfg.models}
        default = next((i for i, m in enumerate(labels) if has_key[m]), 0)
        label = st.selectbox("מודל", labels, index=default,
                             format_func=lambda m: m if has_key[m] else f"{m} (אין מפתח)")
        weeks = st.session_state.state.dataset.weeks
        if "week_request" in st.session_state:
            st.session_state.week = st.session_state.pop("week_request")
        if st.session_state.get("week") not in weeks:
            st.session_state.week = weeks[0]
        st.segmented_control("שבוע לתצוגה", weeks, key="week", format_func=_week_label,
                             required=True, width="stretch")
        st.button("שיחה חדשה", icon=":material/add_comment:", width="stretch",
                  on_click=_new_chat)
        st.caption("שיחה חדשה מאפסת גם שינויים שלא אושרו.")
    return cfg.model(label)


def _render_steps(steps: list[dict]) -> None:
    for s in steps:
        label, failed = step_summary(s["name"], s["arguments"], s["result"])
        with st.status(label, type="step", state="error" if failed else "complete"):
            st.caption(f"`{s['name']}`")
            st.code(json.dumps(s["arguments"], ensure_ascii=False), language="json")
            out = json.dumps(s["result"], ensure_ascii=False, indent=1)
            st.code(out if len(out) < 2500 else out[:2500] + "\n...", language="json")


def _steps_label(m: dict) -> str:
    return f"{len(m['steps'])} צעדים · {m['seconds']} שניות · {m['requests']} בקשות למודל"


def _draw_log() -> None:
    for m in st.session_state.log:
        with st.container(key=f"msg_{m['id']}"):
            with st.chat_message(m["role"], avatar=AVATARS[m["role"]]):
                if m.get("steps"):
                    with st.status(_steps_label(m), type="compact", state="complete"):
                        _render_steps(m["steps"])
                if m.get("error"):
                    st.error(m["text"], icon=":material/error:")
                else:
                    st.markdown(m["text"])


def _ask(choice, cfg, text: str) -> None:
    log = st.session_state.log
    log.append({"id": uuid.uuid4().hex, "role": "user", "text": text})
    with st.container(key=f"msg_{log[-1]['id']}"):
        with st.chat_message("user", avatar=AVATARS["user"]):
            st.markdown(text)

    reply = {"id": uuid.uuid4().hex, "role": "assistant", "steps": [], "requests": 0,
             "seconds": 0}
    try:
        client = make_client(choice)
    except MissingKeyError as exc:
        log.append({**reply, "error": True,
                    "text": f"אין מפתח API למודל הזה. יש להגדיר `{exc.env_name}` ב-Secrets "
                            "או לבחור מודל אחר."})
        return

    state = st.session_state.state
    prompt = build_system_prompt(cfg.today, state.dataset.weeks)
    with st.container(key=f"msg_{reply['id']}"):
        with st.chat_message("assistant", avatar=AVATARS["assistant"]):
            thinking = st.status(":shimmer[הסוכן עובד]", type="compact", expanded=True)

            def on_step(step) -> None:  # draw each tool call as soon as it finishes
                label, failed = step_summary(step.name, step.arguments, step.result)
                thinking.status(label, type="step", state="error" if failed else "complete")

            started = time.monotonic()
            try:
                result, st.session_state.history = run_agent(
                    client, choice.model, state, prompt, st.session_state.history, text,
                    max_steps=cfg.max_steps, temperature=cfg.temperature, on_step=on_step)
            except Exception:  # noqa: BLE001 - never show a traceback to the manager
                thinking.update(label="שגיאה", state="error", expanded=False)
                log.append({**reply, "error": True,
                            "text": "אירעה שגיאה לא צפויה. נסו שוב או התחילו שיחה חדשה."})
                return
            reply.update(
                steps=[{"name": s.name, "arguments": s.arguments, "result": s.result}
                       for s in result.steps],
                requests=result.requests, seconds=round(time.monotonic() - started),
                error=not result.ok,
                text=result.answer if result.ok else result.error_message)
            thinking.update(label=_steps_label(reply),
                            state="complete" if result.ok else "error", expanded=False)
    log.append(reply)

    # Show the week the agent just worked on.
    for s in reversed(reply["steps"]):
        week = s["arguments"].get("week_start") if isinstance(s["arguments"], dict) else None
        if s["name"] in ("solve_schedule", "validate_schedule") and week in state.dataset.weeks:
            st.session_state.week_request = week  # applied before the week widget exists
            break


def _schedule_panel() -> None:
    state: SchedulingState = st.session_state.state
    week = st.session_state.week
    check = validate_schedule(state, week)

    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader(f"לוח {_week_label(week)}", icon=":material/calendar_month:",
                     width="content")
        with st.container(key="validity", width="content"):
            if "error" in check:
                st.badge("אין סידור", icon=":material/hourglass_empty:", color="gray")
            elif check["valid"]:
                st.badge("עומד בכל החוקים", icon=":material/verified:", color="green")
            else:
                st.badge(f"{check['violation_count']} הפרות", icon=":material/report:",
                         color="red")

    if "error" in check:
        st.info("אין עדיין סידור לשבוע הזה. בקשו מהסוכן לבנות אחד.", icon=":material/info:")
        return

    board, n_changed = schedule_html(state, week)
    with st.container(horizontal=True):
        st.metric("שיבוצים", len(state.current.get(week, [])), border=True)
        st.metric("משבצות ששונו", n_changed, border=True)
        st.metric("הפרות", check["violation_count"], border=True)

    st.html(f'<div class="board-wrap">{board}</div>{LEGEND}')

    if not check["valid"]:
        st.error("\n".join(f"- {violation_text(state, v)}" for v in check["violations"]),
                 title="הסידור לא חוקי", icon=":material/gpp_bad:")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("אשר סידור", icon=":material/task_alt:", type="primary",
                     disabled=not check["valid"], width="stretch"):
            st.session_state.saved_path = state.save_confirmed(week)
            st.toast("הסידור נשמר", icon=":material/check_circle:")
    with c2:
        st.download_button("הורדת CSV", schedule_csv(state, week), icon=":material/download:",
                           file_name=f"schedule_{week}.csv", mime="text/csv", width="stretch")
    if st.session_state.saved_path:
        st.success(f"נשמר בקובץ `{st.session_state.saved_path.name}`", icon=":material/save:")


def main() -> None:
    st.set_page_config(page_title="סוכן שיבוץ משמרות", page_icon=":material/warehouse:",
                       layout="wide")
    st.html(STYLE)
    if "state" not in st.session_state:
        _new_chat()
    cfg = _config()
    choice = _sidebar(cfg)

    st.html(f'<div class="masthead"><div class="hazard"></div><div class="kicker">'
            f"SHIFT DISPATCH · <b>{cfg.today}</b> · {choice.label}</div></div>")
    st.title("סוכן שיבוץ משמרות")

    chat_col, board_col = st.columns([1.55, 3], gap="large")
    with chat_col:
        prompt = st.chat_input("כתבו בקשה, למשל: דנה לא יכולה ביום שני הבא",
                               submit_mode="disable")
        if not st.session_state.log:
            slot = st.empty()
            picked = slot.pills("הצעות", list(SUGGESTIONS), label_visibility="collapsed",
                                wrap=True, width="stretch",
                                key=f"suggest_{id(st.session_state.state)}")
            if picked:
                prompt = SUGGESTIONS[picked]
            if prompt:
                slot.empty()
        _draw_log()
        if prompt:
            _ask(choice, cfg, prompt)
            st.rerun()  # redraw the sidebar and the board with the agent's changes
    with board_col:
        _schedule_panel()


main()
