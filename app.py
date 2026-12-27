"""Streamlit UI. All reasoning goes through agent.loop.run_agent; this file only renders.

    streamlit run app.py

Look and feel: colors and fonts live in .streamlit/config.toml. The CSS below only does what
the theme cannot: right-to-left layout, the schedule board, and motion.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import time
import uuid
from datetime import date, timedelta

import streamlit as st

from agent.config import MissingKeyError, get_api_key, load_config, make_client
from agent.loop import run_agent
from agent.prompt import build_system_prompt
from tools.data import week_start_of
from tools.state import SchedulingState
from tools.validate import validate_schedule
from ui.model_choice import first_with_key, shown_models
from ui.schedule_view import (
    employee_html,
    hover_css,
    roster_html,
    schedule_csv,
    schedule_html,
    step_summary,
    violation_text,
    without_schedule,
)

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
[data-testid="stMain"] [data-testid="stMarkdownContainer"],
[data-testid="stMain"] h1 { text-align: start; }
/* A collapsed sidebar is 0 px wide but, in RTL, slides into view: keep its text inside. */
[data-testid="stSidebar"] { overflow: hidden; }
.stApp pre, .stApp code { direction: ltr; text-align: left; }
[data-testid="stDateInput"] [role="group"] { direction: ltr; }

/* Masthead: a forklift drives across the warehouse floor, lifting its pallet on the way. */
.masthead { margin: -0.75rem 0 0; }
.lane { position: relative; height: 80px; overflow: hidden;
  border-bottom: 3px solid #16181B; }
.lane::after { content: ""; position: absolute; inset: auto 0 5px 0; height: 3px;
  background: repeating-linear-gradient(90deg, #F2B544 0 26px, transparent 26px 52px);
  opacity: .8; }
.depot { position: absolute; left: 0; bottom: 0; width: 150px; height: 80px; display: block; }
/* The track starts at the warehouse door's far edge, so the forklift vanishes inside. */
.track { position: absolute; left: 96px; right: 0; top: 0; bottom: 0; overflow: hidden;
  z-index: 1; }
.rig { position: absolute; bottom: 3px; width: 89px; height: 46px;
  animation: drive 15s linear infinite; }
.rig img { width: 100%; height: 100%; display: block; }
@keyframes drive { 0% { left: calc(100% + 10px); } 80%, 100% { left: -100px; } }
.kicker { margin-top: .45rem; font-family: 'JetBrains Mono', monospace; font-size: .72rem;
  letter-spacing: .14em; color: #6B6F76; direction: ltr; text-align: right; }
.kicker b { color: #B45309; }
.stApp h1 { font-size: 2.1rem; padding: .1rem 0 .2rem; }

/* The weekly board. */
.board-wrap { overflow-x: auto; }
.board { width: 100%; border-collapse: separate; border-spacing: 3px; font-size: .74rem;
  table-layout: fixed; min-width: 620px; }
.board col.c-shift { width: 1.8rem; } .board col.c-role { width: 5.2rem; }
.board thead th { background: #16181B; color: #F3F1EC; padding: 7px 4px; font-weight: 600;
  border-radius: 3px; white-space: nowrap; }
.board thead th:empty { background: none; }
.board th.shift { background: #16181B; color: #F2B544; writing-mode: vertical-rl;
  font-family: 'Secular One', sans-serif; font-size: .95rem; letter-spacing: .08em;
  border-radius: 3px; width: 1.8rem; }
.board th.role { background: #E7E3D9; color: #16181B; font-weight: 600; padding: 4px 8px;
  white-space: nowrap; text-align: right; border-radius: 3px; }
.board td { --bg: #fff; --edge: #999; vertical-align: top; padding: 3px 6px; color: #16181B;
  background: var(--bg); border-inline-start: 3px solid var(--edge); border-radius: 2px;
  animation: cell-in .55s cubic-bezier(.2,.7,.2,1) both; animation-delay: calc(var(--i) * 55ms); }
.board tr.group-start > * { box-shadow: inset 0 2px 0 #16181B; }
.board .skill-forklift { --bg: #F8E3C8; --edge: #B45309; }
.board .skill-picker { --bg: #DDE8D5; --edge: #2F6B3A; }
.board .skill-supervisor { --bg: #D9E3EE; --edge: #2B5A8A; }
.board .person { display: block; line-height: 1.35; border-radius: 2px; padding: 0 3px;
  margin: 0 -3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  transition: opacity .15s, background .15s; cursor: default; }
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

/* Board and roster side by side; hovering a person lights up the same person in both. */
.sched { display: flex; gap: 14px; align-items: flex-start; flex-wrap: wrap; }
.sched .board-wrap { flex: 1 1 620px; min-width: 0; }
.sched:has(.roster li:hover) .board .person,
.sched:has(.board .person:hover) .board .person { opacity: .22; }
.roster { flex: 0 0 300px; font-size: .74rem; line-height: 1.2; background: #fff;
  border-radius: 3px; padding: 6px 6px 4px; border: 1px solid #D3CCBE; }
.roster-head { display: flex; justify-content: space-between; align-items: baseline;
  padding: 0 4px 4px; }
.roster-head .ttl { font-family: 'Secular One', sans-serif; font-size: .95rem; }
.roster-head .cnt { color: #6B6F76; font-size: .68rem; }
.roster ul { list-style: none; margin: 0; padding: 0; }
.roster li, .roster .row-head { display: grid; grid-template-columns: 1fr auto 2.6rem;
  align-items: center; gap: 6px; padding: 1px 4px; border-radius: 2px; cursor: default;
  height: 19px;
  transition: background .15s, color .15s; }
.roster li { animation: cell-in .45s both; }
.roster .row-head { color: #6B6F76; font-size: .62rem; }
.roster .row-head .days span { width: 15px; text-align: center; }
.roster li:hover { background: #16181B; color: #F3F1EC; }
.roster li.idle .nm { color: #8A8E95; }
.roster .who { display: flex; align-items: center; gap: 3px; overflow: hidden;
  white-space: nowrap; }
.roster .nm { overflow: hidden; text-overflow: ellipsis; margin-inline-start: 3px; }
.roster .dot { width: 7px; height: 7px; border-radius: 50%; flex: none;
  background: var(--edge); }
.roster .days { display: flex; gap: 2px; }
.roster .days b { width: 15px; height: 15px; border-radius: 2px; background: #EFECE5;
  font-size: .62rem; line-height: 15px; text-align: center; font-weight: 600; }
.roster .days b.on { background: var(--edge); color: #fff; }
.roster .days b.off { background: repeating-linear-gradient(-45deg, #D3CCBE 0 2px,
  #EFECE5 2px 4px); }
.roster .load { position: relative; font-family: 'JetBrains Mono', monospace;
  font-size: .62rem; text-align: center; direction: ltr; }
.roster .load .bar { position: absolute; inset: auto 0 -1px 0; height: 2px;
  background: linear-gradient(90deg, #B45309 calc(var(--load) * 100%), #E7E3D9 0); }
.roster li.full .load { color: #B45309; font-weight: 600; }
.roster .dot.skill-forklift, .roster .days b.skill-forklift { --edge: #B45309; }
.roster .dot.skill-picker, .roster .days b.skill-picker { --edge: #2F6B3A; }
.roster .dot.skill-supervisor, .roster .days b.skill-supervisor { --edge: #2B5A8A; }

/* The same week, one row per employee: columns by day and shift, colour by skill. */
.emp-board { width: 100%; min-width: 940px; table-layout: fixed; border-collapse: separate;
  border-spacing: 1px; font-size: .68rem; }
.emp-board col.c-who { width: 7.6rem; } .emp-board col.c-load { width: 2.6rem; }
.emp-board thead th { background: #16181B; color: #F3F1EC; font-weight: 600; padding: 4px 2px;
  text-align: center; white-space: nowrap; border-radius: 2px; }
.emp-board thead th.sh { background: #E7E3D9; color: #16181B; font-size: .62rem;
  font-weight: 500; padding: 2px 0; }
.emp-board .day-start { border-inline-start: 3px solid #16181B; }
.emp-board tbody th.who { text-align: right; font-weight: 500; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis; padding: 0 5px; background: #fff; }
/* On narrow screens the table scrolls sideways; the names stay in place. */
.emp-board th.who, .emp-board tr:first-child th.corner:first-child { position: sticky;
  inset-inline-start: 0; z-index: 1; }
.emp-board .dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%;
  background: var(--edge); margin-inline-end: 3px; }
.emp-board td { height: 18px; line-height: 16px; padding: 0; text-align: center;
  background: #fff; color: #16181B; white-space: nowrap; overflow: hidden; }
.emp-board td.off { background: repeating-linear-gradient(-45deg, #DCD6CA 0 2px,
  #F3F1EC 2px 5px); }
.emp-board td.on { background: var(--bg); box-shadow: inset 0 -2px 0 var(--edge);
  font-weight: 600; animation: cell-in .45s both; animation-delay: calc(var(--i) * 45ms); }
.emp-board .skill-forklift { --bg: #F8E3C8; --edge: #B45309; }
.emp-board .skill-picker { --bg: #DDE8D5; --edge: #2F6B3A; }
.emp-board .skill-supervisor { --bg: #D9E3EE; --edge: #2B5A8A; }
.emp-board td.changed { background: #FFE29A; outline: 2px solid #16181B; outline-offset: -2px; }
.emp-board td.removed { color: #6B3A08; outline: 1px dashed #B45309; outline-offset: -1px; }
.emp-board td.load { font-family: 'JetBrains Mono', monospace; font-size: .64rem;
  direction: ltr; }
.emp-board tr.full td.load { color: #9A4508; font-weight: 700; }
.emp-board tr.idle th.who { color: #6B6F76; }
.emp-board tbody tr:hover th.who, .emp-board tbody tr:hover td.load { background: #16181B;
  color: #F2B544; }

/* Chat messages and the status badge slide in once, when they first appear. */
[class*="st-key-msg_"] { animation: msg-in .45s ease-out both; }
.st-key-validity { animation: pop .5s cubic-bezier(.3,1.6,.5,1) both; }
@keyframes msg-in { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; } }
@keyframes pop { from { opacity: 0; transform: scale(.85); } to { opacity: 1; transform: none; } }

@media (prefers-reduced-motion: reduce) {
  .rig, .board td, .emp-board td, .roster li, [class*="st-key-msg_"],
  .st-key-validity { animation: none !important; }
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
LEGEND_EMPLOYEE = LEGEND.replace("</div>", (
    '<span style="--bg:#fff;--edge:#B45309"><s>הוסר בבנייה האחרונה</s></span>'
    '<span style="--bg:repeating-linear-gradient(-45deg,#DCD6CA 0 2px,#F3F1EC 2px 5px);'
    '--edge:#D3CCBE">לא זמין</span></div>'))
BOARD_VIEWS = {"employee": ":material/groups: לפי עובד",
               "shift": ":material/view_agenda: לפי משמרת"}


# Drawn facing left: it drives in the reading direction of the Hebrew page.
_FORKLIFT_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 112 58">
<style>
.wheel { transform-box: fill-box; transform-origin: center; animation: spin .7s linear infinite; }
.carriage { animation: lift 16s ease-in-out infinite; }
.beacon { animation: blink .9s steps(2, start) infinite; }
.puff { transform-box: fill-box; transform-origin: center; animation: puff 1.4s ease-out infinite; }
.p2 { animation-delay: .7s; }
@keyframes spin { to { transform: rotate(-360deg); } }
@keyframes lift { 0%, 22% { transform: translateY(0); } 36%, 62% { transform: translateY(-17px); }
  76%, 100% { transform: translateY(0); } }
@keyframes blink { to { opacity: .15; } }
@keyframes puff { from { opacity: .55; transform: translate(0, 0) scale(.6); }
  to { opacity: 0; transform: translate(14px, -10px) scale(1.6); } }
@media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
</style>
  <circle class="puff" cx="103" cy="20" r="3" fill="#B9B3A6"/>
  <circle class="puff p2" cx="103" cy="20" r="3" fill="#B9B3A6"/>
  <rect x="99" y="21" width="3" height="8" fill="#3B3F45"/>
  <g class="carriage">
    <rect x="2" y="44" width="22" height="3" fill="#3B3F45"/>
    <rect x="3" y="40" width="20" height="4" fill="#8A5A2B"/>
    <rect x="4" y="27" width="9" height="13" fill="#C9894B" stroke="#8A5A2B"/>
    <rect x="13" y="31" width="9" height="9" fill="#D9A066" stroke="#8A5A2B"/>
    <rect x="22" y="14" width="3" height="33" fill="#3B3F45"/>
  </g>
  <rect x="25" y="6" width="4" height="44" fill="#16181B"/>
  <path d="M29 30 H76 L80 22 H96 Q100 22 100 27 V46 Q100 50 96 50 H29 Z" fill="#F2B544"
        stroke="#16181B" stroke-width="1.5"/>
  <rect x="83" y="25" width="13" height="21" rx="2" fill="#16181B"/>
  <path d="M38 30 L44 8 H74 L76 30" fill="none" stroke="#16181B" stroke-width="2.4"/>
  <rect x="42" y="6" width="34" height="3" rx="1" fill="#16181B"/>
  <rect class="beacon" x="56" y="1" width="6" height="5" rx="2" fill="#F97316"/>
  <circle cx="57" cy="17" r="4" fill="#16181B"/>
  <path d="M53 30 Q57 21 62 23 L64 30 Z" fill="#2B5A8A"/>
  <rect x="31" y="36" width="44" height="2" fill="#16181B" opacity=".35"/>
  <g class="wheel"><circle cx="42" cy="49" r="8" fill="#16181B"/>
    <circle cx="42" cy="49" r="3" fill="#B9B3A6"/><rect x="41" y="42" width="2" height="4"
    fill="#B9B3A6"/></g>
  <g class="wheel"><circle cx="88" cy="50" r="7" fill="#16181B"/>
    <circle cx="88" cy="50" r="2.6" fill="#B9B3A6"/><rect x="87" y="44" width="2" height="3"
    fill="#B9B3A6"/></g>
</svg>
"""
_DEPOT_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 150 80">
<style>.lamp { animation: glow 2.4s ease-in-out infinite; }
@keyframes glow { 50% { opacity: .35; } }
@media (prefers-reduced-motion: reduce) { * { animation: none !important; } }</style>
  <rect x="2" y="18" width="146" height="62" fill="#D3CCBE" stroke="#16181B" stroke-width="2"/>
  <path d="M12 18 V80 M22 18 V80 M32 18 V80 M42 18 V80 M52 18 V80 M62 18 V80 M72 18 V80
           M82 18 V80" stroke="#B9B3A6" stroke-width="1.2"/>
  <path d="M-2 20 L75 2 L152 20 Z" fill="#16181B"/>
  <rect x="10" y="30" width="64" height="16" rx="2" fill="#F2B544" stroke="#16181B"/>
  <text x="42" y="42" text-anchor="middle" font-family="Rubik, Arial, sans-serif"
        font-size="11" font-weight="700" fill="#16181B">מחסן</text>
  <rect x="92" y="22" width="52" height="58" fill="#F2B544"/>
  <path d="M92 30 l8 -8 M92 42 l20 -20 M92 54 l32 -32 M92 66 l44 -44 M92 78 l52 -52
           M104 80 l40 -40 M116 80 l28 -28 M128 80 l16 -16" stroke="#16181B" stroke-width="4"/>
  <rect x="96" y="26" width="44" height="54" fill="#0B0C0E"/>
  <rect x="96" y="26" width="44" height="8" fill="#6B6F76"/>
  <path d="M96 28 H140 M96 30.5 H140 M96 33 H140" stroke="#3B3F45" stroke-width=".8"/>
  <rect class="lamp" x="114" y="14" width="8" height="5" rx="2" fill="#F97316"/>
</svg>
"""
DEPOT = ('<img class="depot" alt="" src="data:image/svg+xml;base64,'
         f'{base64.b64encode(_DEPOT_SVG.encode()).decode()}">')
# st.html strips inline <svg>, so the drawing travels as an image with its own animations.
FORKLIFT = ('<img alt="" src="data:image/svg+xml;base64,'
            f'{base64.b64encode(_FORKLIFT_SVG.encode()).decode()}">')
MAX_WEEKS_AHEAD = 52


@st.cache_resource
def _config():
    return load_config()


def _week_label(week: str) -> str:
    d = date.fromisoformat(week)
    return f"שבוע {d.day}/{d.month}"


def _set_week(week: str) -> None:
    st.session_state.week = week
    st.session_state.week_pick = date.fromisoformat(week)


def _shift_week(days: int) -> None:
    _set_week((date.fromisoformat(st.session_state.week) + timedelta(days=days)).isoformat())


def _picked_week() -> None:
    picked = st.session_state.week_pick
    if picked:
        _set_week(week_start_of(picked.isoformat()))


def _week_nav(cfg, busy: bool) -> None:
    """Any week from this one on: arrows, a date picker and the weeks the session has data for."""
    first = date.fromisoformat(week_start_of(cfg.today))
    last = first + timedelta(weeks=MAX_WEEKS_AHEAD)
    if "week_request" in st.session_state:  # the agent worked on a week: show it
        _set_week(st.session_state.pop("week_request"))
    if "week" not in st.session_state:
        _set_week(first.isoformat())
    week = date.fromisoformat(st.session_state.week)
    with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
        st.button("", icon=":material/chevron_right:", help="השבוע הקודם",
                  disabled=busy or week <= first, on_click=_shift_week, args=(-7,), key="prev_week")
        st.date_input("שבוע", key="week_pick", min_value=first, max_value=last,
                      format="DD/MM/YYYY", on_change=_picked_week, width=140, disabled=busy,
                      label_visibility="collapsed",
                      help="בחרו כל תאריך: הלוח עובר לשבוע (ראשון עד שבת) שבו הוא נמצא")
        st.button("", icon=":material/chevron_left:", help="השבוע הבא",
                  disabled=busy or week >= last, on_click=_shift_week, args=(7,), key="next_week")
        weeks = st.session_state.state.dataset.weeks
        key = f"jump_{len(weeks)}"  # a new key when a week is opened: new options
        st.session_state[key] = st.session_state.week if st.session_state.week in weeks else None
        st.pills("שבועות עם נתונים", weeks, format_func=_week_label, key=key,
                 label_visibility="collapsed", on_change=_jumped, args=(key,), disabled=busy)


def _jumped(key: str) -> None:
    if st.session_state[key]:
        _set_week(st.session_state[key])


def _new_chat() -> None:
    # A new chat starts from the latest approved schedule of each week (data/runtime/).
    st.session_state.state = SchedulingState.resume()
    st.session_state.state.today = _config().today  # what already happened stays as it is
    st.session_state.state.now_shift = _config().now_shift
    st.session_state.history = []  # text-only turns sent to the model
    st.session_state.log = []  # what the UI shows


def _sidebar(cfg):
    with st.sidebar:
        st.subheader("מוקד שיבוץ", icon=":material/warehouse:")
        st.caption("סוכן עם 4 כלים: קריאת סידור, עדכון זמינות, פותר אופטימיזציה ובדיקת חוקים.")
        shown = shown_models()
        labels = [m.label for m in shown]
        has_key = {m.label: bool(get_api_key(m)) for m in shown}
        label = st.selectbox("מודל", labels, index=first_with_key(labels, has_key),
                             format_func=lambda m: m if has_key[m] else f"{m} (אין מפתח)")
        if not has_key[label]:
            st.warning(f"אין מפתח למודל הזה. יש להגדיר `{cfg.model(label).api_key_env}` "
                       "ב-Secrets או לבחור מודל אחר.")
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
    """Answer one request. The agent works on a copy of the state, which replaces the shown one
    only when the answer is complete: a click, a refresh or a provider error in the middle
    leaves the schedule exactly as the manager last saw it."""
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

    state = copy.deepcopy(st.session_state.state)
    prompt = build_system_prompt(cfg.today, state.dataset.weeks, cfg.now_shift)
    with st.container(key=f"msg_{reply['id']}"):
        with st.chat_message("assistant", avatar=AVATARS["assistant"]):
            thinking = st.status(":shimmer[הסוכן עובד]", type="compact", expanded=True)

            def on_step(step) -> None:  # draw each tool call as soon as it finishes
                label, failed = step_summary(step.name, step.arguments, step.result)
                thinking.status(label, type="step", state="error" if failed else "complete")

            started = time.monotonic()
            try:
                result, history = run_agent(
                    client, choice.model, state, prompt, st.session_state.history, text,
                    max_steps=cfg.max_steps, temperature=cfg.temperature, on_step=on_step)
            except Exception:  # noqa: BLE001 - never show a traceback to the manager
                thinking.update(label="שגיאה", state="error", expanded=False)
                log.append({**reply, "error": True,
                            "text": "אירעה שגיאה לא צפויה. הסידור לא השתנה. נסו שוב או "
                                    "התחילו שיחה חדשה."})
                return
            except BaseException:  # Streamlit stops the script when the user clicks elsewhere
                log.append({**reply, "error": True,
                            "text": "הבקשה הופסקה לפני שהסתיימה. הסידור לא השתנה."})
                raise
            if result.ok:
                st.session_state.state, st.session_state.history = state, history
            reply.update(
                steps=[{"name": s.name, "arguments": s.arguments, "result": s.result}
                       for s in result.steps],
                requests=result.requests, seconds=round(time.monotonic() - started),
                error=not result.ok,
                text=result.answer if result.ok
                else f"{result.error_message} הסידור לא השתנה.")
            thinking.update(label=_steps_label(reply),
                            state="complete" if result.ok else "error", expanded=False)
    log.append(reply)

    # Show the week the agent just worked on.
    for s in reversed(reply["steps"]):
        week = s["arguments"].get("week_start") if isinstance(s["arguments"], dict) else None
        if s["name"] in ("solve_schedule", "validate_schedule") and week in state.dataset.weeks:
            st.session_state.week_request = week  # applied before the week widget exists
            break


def _open_week(week: str) -> None:
    result = st.session_state.state.open_week(week)
    if "error" in result:
        st.toast(result["error"], icon=":material/error:")
    else:
        st.toast(f"{_week_label(week)} נפתח: יש דרישות וזמינות, אפשר לבנות סידור",
                 icon=":material/event_available:")


def _request(text: str) -> None:
    st.session_state.pending_prompt = text


def _fingerprint(state: SchedulingState, weeks: list[str]) -> str:
    """Identifies exactly what is on the board, so a click approves that and nothing newer."""
    rows = [[w, state.current.get(w, [])] for w in weeks]
    changes = sorted([*k, v] for k, v in state.overrides.items())
    return hashlib.sha1(json.dumps([rows, changes], sort_keys=True).encode()).hexdigest()


def _approve(weeks: list[str], shown: str) -> None:
    state: SchedulingState = st.session_state.state
    if _fingerprint(state, weeks) != shown:
        st.toast("הסידור השתנה מאז שהוצג. בדקו אותו ואשרו שוב.", icon=":material/error:")
        return
    result = state.approve(weeks)
    if "error" in result:
        st.toast("לא נשמר: הסידור המאושר היה מפר חוק", icon=":material/error:")
    else:
        st.toast("הסידור נשמר", icon=":material/check_circle:")


def _approval(state: SchedulingState, week: str, busy: bool) -> None:
    """The approve button. What is saved must be legal next to the APPROVED neighbour weeks."""
    problems = state.approval_problems([week])
    weeks = [week]
    if problems:  # is it legal together with the neighbour's changes, not approved yet?
        near = [(date.fromisoformat(week) + timedelta(days=d)).isoformat() for d in (-7, 7)]
        changed = [w for w in near if state.current.get(w) and not state.is_approved(w)]
        both = sorted([week, *changed])
        if changed and not state.approval_problems(both):
            weeks, problems = both, []
            st.warning("הסידור הזה נשען על שינויים שעוד לא אושרו ב"
                       + " וב".join(_week_label(w) for w in changed)
                       + ". אישור שלו לבדו היה שומר צירוף לא חוקי, ולכן מאשרים יחד.",
                       icon=":material/link:")
        else:
            st.error("\n".join(f"- {violation_text(state, v)}" for v in problems),
                     title="אי אפשר לאשר מול השבוע השכן המאושר", icon=":material/gpp_bad:")
    saved = week in state.loaded and state.is_approved(week)
    st.button("אשר סידור" if len(weeks) == 1 else "אשר את השבועות יחד",
              icon=":material/task_alt:", type="primary", width="stretch", key="approve",
              disabled=busy or saved or bool(problems),
              on_click=_approve, args=(weeks, _fingerprint(state, weeks)))
    if saved:
        st.success(f"נשמר בקובץ `{state.loaded[week].name}`", icon=":material/save:")
    elif week in state.loaded:
        st.caption("יש שינויים שעוד לא אושרו ולא נשמרו.")


def _schedule_panel(cfg, busy: bool = False) -> None:
    """`busy`: the agent is working. The board stays visible, its buttons are locked."""
    state: SchedulingState = st.session_state.state
    with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
        _week_nav(cfg, busy)
    week = st.session_state.week

    if week not in state.dataset.weeks:
        with st.container(border=True):
            st.markdown(f"#### :material/event_upcoming: {_week_label(week)}: עוד אין נתונים")
            st.caption("בקבצי הנתונים יש שני שבועות. לשבוע אחר ניצור דרישות וזמינות לפי אותם "
                       "הרגלים (מי לא עובד בלילות, מי לא בשישי, ימי חופש אקראיים). הנתונים "
                       "קבועים לכל שבוע ונשמרים רק בשיחה הזו; קבצי ה-CSV לא משתנים.")
            st.button("פתח את השבוע", icon=":material/add_circle:", type="primary",
                      disabled=busy,
                      on_click=_open_week, args=(week,))
        return

    check = validate_schedule(state, week)
    has_schedule = "error" not in check
    # A schedule that breaks a rule is never put on the board or in the file: after an absence
    # with no solution the previous schedule stays in the session, but nobody may work by it.
    usable = has_schedule and check["valid"]
    shown = state if usable or not has_schedule else without_schedule(state, week)
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.markdown(f"**לוח {_week_label(week)}**", width="content")
        with st.container(key="validity", width="content"):
            if not has_schedule:
                st.badge("אין סידור", icon=":material/hourglass_empty:", color="gray")
            elif check["valid"]:
                st.badge("עומד בכל החוקים", icon=":material/verified:", color="green")
            else:
                st.badge(f"{check['violation_count']} הפרות", icon=":material/report:",
                         color="red")
        if usable:
            _, n_changed = schedule_html(state, week)
            st.badge(f"{len(state.current.get(week, []))} שיבוצים", color="gray")
            st.badge(f"{n_changed} משבצות שונו", color="orange" if n_changed else "gray")
        if week in state.loaded:  # this week started from a schedule the manager approved
            st.badge("מאושר" if state.is_approved(week) else "מבוסס על סידור מאושר",
                     icon=":material/task_alt:", color="blue",
                     help=f"נטען מהקובץ {state.loaded[week].name}")
        view = st.segmented_control(
            "תצוגת הסידור", list(BOARD_VIEWS), default="employee", required=True,
            format_func=BOARD_VIEWS.get, key="board_view", label_visibility="collapsed")

    if not has_schedule:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption("אין עדיין סידור לשבוע הזה. ברשימת העובדים רואים כבר מי זמין.")
            st.button("בקש מהסוכן לבנות סידור", icon=":material/smart_toy:", type="primary",
                      disabled=busy,
                      on_click=_request,
                      args=(f"בנה סידור לשבוע שמתחיל ב-{week} ובדוק שאין הפרות.",))

    if has_schedule and not usable:
        st.error("\n".join(f"- {violation_text(state, v)}" for v in check["violations"]),
                 title="הסידור הקודם כבר לא חוקי, ולכן הוא לא מוצג",
                 icon=":material/gpp_bad:")
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption("אי אפשר לאשר או להוריד אותו. הלוח מראה רק מי זמין. אפשר לשנות זמינות, "
                       "לבנות מחדש, או לבקש מהסוכן לחזור לסידור המאושר.")
            st.button("בקש מהסוכן לבנות מחדש", icon=":material/smart_toy:", disabled=busy,
                      on_click=_request,
                      args=(f"בנה מחדש את הסידור לשבוע שמתחיל ב-{week} ובדוק שאין הפרות.",))

    if view == "employee":
        st.html(f'<div class="board-wrap">{employee_html(shown, week)}{LEGEND_EMPLOYEE}</div>')
    else:
        board, _ = schedule_html(shown, week)
        st.html(f'{hover_css(state)}<div class="sched"><div class="board-wrap">{board}{LEGEND}'
                f'</div>{roster_html(shown, week)}</div>')

    if has_schedule and check.get("past_violations"):
        st.info("\n".join(f"- {violation_text(state, v)}" for v in check["past_violations"]),
                title="כבר קרה, ולא משפיע על תקינות ההמשך", icon=":material/history:")

    if usable:
        c1, c2 = st.columns(2)
        with c1:
            _approval(state, week, busy)
        with c2:
            st.download_button("הורדת CSV", schedule_csv(state, week),
                               icon=":material/download:", file_name=f"schedule_{week}.csv",
                               mime="text/csv", width="stretch")


def main() -> None:
    st.set_page_config(page_title="סוכן שיבוץ משמרות", page_icon=":material/warehouse:",
                       layout="wide", initial_sidebar_state="collapsed")
    st.html(STYLE)
    if "state" not in st.session_state:
        _new_chat()
    cfg = _config()
    choice = _sidebar(cfg)

    now = (f" · <b>{cfg.now_shift.upper()}</b> NEXT" if cfg.now_shift in ("evening", "night")
           else "")  # shifts of today before it already happened
    st.html(f'<div class="masthead"><div class="lane">{DEPOT}<div class="track">'
            f'<div class="rig">{FORKLIFT}</div></div></div>'
            f'<div class="kicker">SHIFT DISPATCH · <b>{cfg.today}</b>{now} · {choice.label}</div>'
            "</div>")
    st.title("סוכן שיבוץ משמרות")

    chat_col, board_col = st.columns([1, 3.3], gap="medium")
    with chat_col:
        # The request box sits on top; the conversation scrolls inside its own box below it,
        # so the page keeps the whole board.
        typed = st.chat_input("כתבו בקשה לסוכן", submit_mode="disable")
        with st.container(height=560, border=True, autoscroll=True, key="chat_box"):
            prompt = st.session_state.pop("pending_prompt", None)
            if not st.session_state.log and not prompt:
                st.caption("נסו אחת מהבקשות, או כתבו משלכם:")
                picked = st.pills("הצעות", list(SUGGESTIONS), label_visibility="collapsed",
                                  key=f"suggest_{id(st.session_state.state)}")
                if picked:
                    prompt = SUGGESTIONS[picked]
            _draw_log()
            turn = st.container()
        if typed:
            st.session_state.pending_prompt = typed
            st.rerun()
    with board_col:  # drawn before the agent starts, with its buttons locked while it works
        _schedule_panel(cfg, busy=bool(prompt))
    if prompt:
        with turn:
            _ask(choice, cfg, prompt)
        st.rerun()  # redraw the board with the agent's changes


main()
