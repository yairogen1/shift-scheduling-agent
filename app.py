"""Streamlit UI. All reasoning goes through agent.loop.run_agent; this file only renders.

    streamlit run app.py
"""

from __future__ import annotations

import json

import streamlit as st

from agent.config import MissingKeyError, get_api_key, load_config, make_client
from agent.loop import run_agent
from agent.prompt import build_system_prompt
from tools.state import SchedulingState
from tools.validate import validate_schedule
from ui.schedule_view import SKILL_COLORS, grid_styles, schedule_csv, schedule_grid, violation_text

EXAMPLES = [
    "מי עובד ביום שלישי בבוקר השבוע?",
    "דנה כהן לא יכולה לעבוד ביום שני הבא. תעדכן את הסידור.",
    "יוסי חולה מחר, מי יחליף אותו?",
    "בנה סידור לשבוע הבא ובדוק שאין הפרות.",
    "תבטל את דנה ביום שישי הבא ותבנה סידור מחדש.",
]

STEP_NAMES_HE = {"get_week": "קריאת סידור וזמינות", "update_availability": "עדכון זמינות",
                 "solve_schedule": "בניית סידור (פותר)", "validate_schedule": "בדיקת חוקים"}

RTL_CSS = """
<style>
.stApp, .stMarkdown, .stChatMessage, [data-testid="stSidebar"], .stAlert,
[data-testid="stExpander"], .stButton, .stSelectbox { direction: rtl; text-align: right; }
[data-testid="stChatInput"] textarea { direction: rtl; text-align: right; }
.schedule-table { overflow-x: auto; }
.schedule-table table { width: 100%; border-collapse: collapse; font-size: 0.85rem; }
.schedule-table th, .schedule-table td { border: 1px solid #ccc; padding: 4px 6px;
  vertical-align: top; white-space: pre-line; color: #222; }
.schedule-table th { background: #f2f2f2; }
code, pre { direction: ltr; text-align: left; }
</style>
"""


@st.cache_resource
def _config():
    return load_config()


def _new_chat() -> None:
    st.session_state.state = SchedulingState.fresh()
    st.session_state.history = []  # text-only turns sent to the model
    st.session_state.log = []  # what the UI shows: role, text, steps, requests
    st.session_state.saved_path = None


def _sidebar(cfg):
    with st.sidebar:
        st.header("הגדרות")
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
        st.selectbox("שבוע לתצוגה", weeks, key="week")
        if st.button("שיחה חדשה", use_container_width=True):
            _new_chat()
            st.rerun()
        st.caption("שיחה חדשה מאפסת גם שינויים שלא אושרו.")
        st.subheader("שאלות לדוגמה")
        for q in EXAMPLES:
            if st.button(q, key=f"ex_{q}", use_container_width=True):
                st.session_state.pending = q
    return cfg.model(label)


def _render_steps(steps, requests):
    with st.expander(f"צעדי הסוכן ({len(steps)} קריאות לכלים, {requests} בקשות למודל)"):
        if not steps:
            st.write("הסוכן ענה בלי להשתמש בכלים.")
        for i, s in enumerate(steps, 1):
            st.markdown(f"**{i}. {STEP_NAMES_HE.get(s['name'], s['name'])}** `{s['name']}`")
            st.code(json.dumps(s["arguments"], ensure_ascii=False, indent=1), language="json")
            out = json.dumps(s["result"], ensure_ascii=False, indent=1)
            st.code(out if len(out) < 3000 else out[:3000] + "\n...", language="json")


def _ask(choice, cfg, text: str) -> None:
    log = st.session_state.log
    log.append({"role": "user", "text": text})
    state = st.session_state.state
    try:
        client = make_client(choice)
    except MissingKeyError as exc:
        log.append({"role": "assistant", "error": True,
                    "text": f"אין מפתח API למודל הזה. יש להגדיר `{exc.env_name}` ב-Secrets "
                            "או לבחור מודל אחר."})
        return
    prompt = build_system_prompt(cfg.today, state.dataset.weeks)
    with st.spinner("הסוכן עובד..."):
        try:
            result, st.session_state.history = run_agent(
                client, choice.model, state, prompt, st.session_state.history, text,
                max_steps=cfg.max_steps, temperature=cfg.temperature)
        except Exception:  # noqa: BLE001 - never show a traceback to the manager
            log.append({"role": "assistant", "error": True,
                        "text": "אירעה שגיאה לא צפויה. נסו שוב או התחילו שיחה חדשה."})
            return
    steps = [{"name": s.name, "arguments": s.arguments, "result": s.result}
             for s in result.steps]
    log.append({"role": "assistant", "error": not result.ok,
                "text": result.answer if result.ok else result.error_message,
                "steps": steps, "requests": result.requests})
    # Show the week the agent just worked on.
    for s in reversed(steps):
        week = s["arguments"].get("week_start") if isinstance(s["arguments"], dict) else None
        if s["name"] in ("solve_schedule", "validate_schedule") and week in state.dataset.weeks:
            st.session_state.week_request = week  # applied before the week widget exists
            break


def _schedule_panel():
    state: SchedulingState = st.session_state.state
    week = st.session_state.week
    st.subheader(f"סידור לשבוע שמתחיל ב-{week}")
    names, changed = schedule_grid(state, week)
    html = names.style.apply(lambda _: grid_styles(changed), axis=None).to_html()
    st.markdown(f'<div class="schedule-table">{html}</div>', unsafe_allow_html=True)
    legend = " ".join(
        f'<span style="background:{c};padding:2px 8px;border-radius:4px;color:#222">{n}</span>'
        for n, c in zip(["מלגזן", "מלקט", "אחראי משמרת"], SKILL_COLORS.values(), strict=True))
    legend += (' <span style="background:#fff3a0;border:2px solid #e0a800;padding:2px 8px;'
               'border-radius:4px;color:#222">שונה בבנייה האחרונה</span>')
    st.markdown(legend, unsafe_allow_html=True)

    check = validate_schedule(state, week)
    if "error" in check:
        st.info("אין עדיין סידור לשבוע הזה. בקשו מהסוכן לבנות אחד.")
        return
    if check["valid"]:
        st.success("✅ הסידור עומד בכל החוקים.")
    else:
        st.error(f"נמצאו {check['violation_count']} הפרות:")
        for v in check["violations"]:
            st.markdown(f"- {violation_text(state, v)}")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("אשר סידור", type="primary", disabled=not check["valid"],
                     use_container_width=True):
            st.session_state.saved_path = state.save_confirmed(week)
    with c2:
        st.download_button("הורדת CSV", schedule_csv(state, week),
                           file_name=f"schedule_{week}.csv", mime="text/csv",
                           use_container_width=True)
    if st.session_state.saved_path:
        st.success(f"הסידור נשמר: `{st.session_state.saved_path.name}`")


def main() -> None:
    st.set_page_config(page_title="סוכן שיבוץ משמרות", page_icon="📅", layout="wide")
    st.markdown(RTL_CSS, unsafe_allow_html=True)
    if "state" not in st.session_state:
        _new_chat()
    cfg = _config()
    choice = _sidebar(cfg)

    st.title("📅 סוכן שיבוץ משמרות למחסן")
    st.caption(f"היום (לצורך ההדגמה): {cfg.today} · מודל: {choice.label}")
    chat_col, table_col = st.columns([2, 3])

    with chat_col:
        text = st.chat_input("כתבו בקשה, למשל: דנה לא יכולה ביום שני הבא")
        text = text or st.session_state.pop("pending", None)
        for m in st.session_state.log:
            with st.chat_message(m["role"]):
                (st.error if m.get("error") else st.markdown)(m["text"])
                if "steps" in m:
                    _render_steps(m["steps"], m["requests"])
        if text:
            with st.chat_message("user"):
                st.markdown(text)
            _ask(choice, cfg, text)
            st.rerun()  # redraw the sidebar and the table with the agent's changes
    with table_col:
        _schedule_panel()


main()
