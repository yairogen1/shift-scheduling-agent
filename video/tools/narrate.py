"""Generate the Hebrew narration with edge-tts (free Microsoft Neural voices).

Reads video/narration.json ({scene_id: text}) and writes, per scene:
  public/voice/<scene_id>.mp3          the audio
  src/data/voice/<scene_id>.json       word timings (ms) for captions and scene timing

edge-tts is a video-only tool, so it lives in its own venv and not in requirements.txt:
    python3 -m venv video/.venv-video && video/.venv-video/bin/pip install edge-tts==7.4.2
    video/.venv-video/bin/python video/tools/narrate.py [scene_id ...]

Pronunciation markup: "[spoken|shown]" sends `spoken` to the voice (niqqud, phonetic spelling)
and keeps `shown` in the captions and word timings, e.g. "[מַלְגְּזָן|מלגזן]" or
"[פְּרוֹמְפְּט|prompt]". Both sides must have the same number of words. Animation cues search the
shown text, so they keep working.
"""

import asyncio
import json
import re
import sys
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1]
VOICE = "he-IL-AvriNeural"  # chosen by the team, 2026-12-06
RATE = "-4%"
MARKUP = re.compile(r"\[([^|\]]+)\|([^\]]+)\]")
NIQQUD = re.compile(r"[\u0591-\u05C7]")
PUNCT = ".,:;?!\"()"


def split_markup(text: str) -> tuple[str, str, dict[str, str]]:
    """Return (spoken text, shown text, {spoken word: shown word}) for "[spoken|shown]" markup."""
    spoken, shown = MARKUP.sub(r"\1", text), MARKUP.sub(r"\2", text)
    s_words, d_words = spoken.split(), shown.split()
    if len(s_words) != len(d_words):
        raise ValueError(f"markup changes the word count: {text}")
    pairs = zip(s_words, d_words, strict=True)
    return spoken, shown, {a.strip(PUNCT): b.strip(PUNCT) for a, b in pairs if a != b}


async def narrate(scene_id: str, text: str) -> None:
    spoken, text, shown = split_markup(text)
    audio_path = VIDEO / "public" / "voice" / f"{scene_id}.mp3"
    timing_path = VIDEO / "src" / "data" / "voice" / f"{scene_id}.json"
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    timing_path.parent.mkdir(parents=True, exist_ok=True)

    import edge_tts  # only this function needs it (voice_gemini.py imports the rest)

    words = []
    comm = edge_tts.Communicate(spoken, VOICE, rate=RATE, boundary="WordBoundary")
    with open(audio_path, "wb") as audio:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                audio.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000  # 100-ns ticks -> ms
                text = shown.get(chunk["text"], chunk["text"])
                words.append({"text": text, "startMs": round(start),
                              "endMs": round(start + chunk["duration"] / 10_000)})
    leftover = [w["text"] for w in words if NIQQUD.search(w["text"])]
    if leftover:  # a marked word was split differently by the voice; captions would show niqqud
        raise ValueError(f"{scene_id}: niqqud left in captions: {leftover}")
    timing = {"voice": VOICE, "rate": RATE, "text": text, "spoken": spoken, "words": words,
              "endMs": words[-1]["endMs"] if words else 0}
    timing_path.write_text(json.dumps(timing, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{scene_id}: {len(words)} words, {timing['endMs'] / 1000:.1f}s")


def holdout_text(chosen: dict, other: dict) -> str:
    a, b = chosen["holdout"], other["holdout"]
    if a == b:
        return f"כל אחד מהם הצליח ב-{a}"
    return f"הראשון הצליח ב-{a} והשני ב-{b}"


def eval_text(variants: dict) -> str:
    """Fill the evaluation narration from src/data/eval.json (written by export_eval.py)."""
    ev = json.loads((VIDEO / "src" / "data" / "eval.json").read_text(encoding="utf-8"))
    chosen = next(m for m in ev["models"] if m["short"] == ev["chosen"])
    other = next(m for m in ev["models"] if m["short"] != ev["chosen"])
    leader = next(m for m in ev["models"] if m["short"] == ev["leader"])
    if ev["overlap"] and (leader is chosen or ev["faster"] != ev["leader"]):
        raise ValueError("the narration says the other model leads because it is faster")
    runs = ev["runs_per_question"]
    ctx = {
        "n_questions": ev["n_questions"],
        "runs_text": "כל [שְׁאֵלָה|שאלה] פעם אחת" if runs == 1 else f"כל [שְׁאֵלָה|שאלה] {runs} פעמים",
        "chosen": chosen["spoken"], "chosen_c": chosen["c"], "chosen_n": chosen["n"],
        "other": other["spoken"], "other_c": other["c"], "other_n": other["n"],
        "leader_short": leader["spoken_short"], "chosen_short": chosen["spoken_short"],
        "speedup": f"{ev['speedup']:g}",  # 2.0 -> "2"
        "holdout_n": ev["holdout"]["n"],
        "holdout_text": holdout_text(chosen, other),
    }
    return variants["overlap" if ev["overlap"] else "clear"].format(**ctx)


# Masculine number words for counts of "שיבוצים" (TTS guesses the gender of a bare digit wrong).
MASC = {1: "אֶחָד", 2: "שְׁנַיִם", 3: "שְׁלוֹשָׁה", 4: "אַרְבָּעָה", 5: "חֲמִשָּׁה", 6: "שִׁשָּׁה",
        7: "שִׁבְעָה", 8: "שְׁמוֹנָה", 9: "תִּשְׁעָה", 10: "עֲשָׂרָה"}


def masc(n: int) -> str:
    """"[spoken|shown]" markup that says a small count in the masculine and shows the digit."""
    return f"[{MASC[n]}|{n}]" if n in MASC else str(n)


def masc_construct(n: int) -> str:
    """Like masc(), before a noun: "שני שיבוצים", not "שניים שיבוצים"."""
    return "[שְׁנֵי|2]" if n == 2 else masc(n)


def events_text(variants: dict) -> str:
    """Fill the phase-2 narration (CSP comparison, Monte Carlo) from src/data/eval.json."""
    ev = json.loads((VIDEO / "src" / "data" / "eval.json").read_text(encoding="utf-8"))["events"]
    m, ch, mc = ev["methods"], ev["absent_changes"], ev["mc_agent"]
    n = m["agent"]["n"]
    if not (m["csp"]["c"] == n and m["agent"]["c"] == n and m["csp"]["median_s"] < 0.1):
        raise ValueError("the events narration claims CSP and the agent solved all, CSP < 0.1 s")
    if not (ch["csp"] > ch["cpsat"] == ch["agent"] == 2 and m["cpsat"]["c"] == n == 6
            and m["cpsat"]["median_s"] < 0.1):
        raise ValueError("the narration says: CP-SAT 6/6 at once, one absence in 2 changes")
    if mc["failed"] != 1:
        raise ValueError("the events narration describes exactly one failed event")
    return variants["template"].format(
        n=masc(n), csp_changes=ch["csp"], min_changes=masc(ch["cpsat"]),
        llm_c=masc(m["llm_only"]["c"]),
        llm_min=round(m["llm_only"]["median_s"] / 60), agent_s=round(m["agent"]["median_s"]),
        mc_handled=mc["handled"], mc_events=mc["events"])


def midweek_check() -> int:
    """Check every claim of the mid-week narration against the recorded take; return the
    number of assignments that changed hands.

    The take approves the published week, a forklift operator calls off just before the
    evening shift, and the fix is approved again. The claims: nothing before the cut moved
    (Sunday-Tuesday and this morning), one forklift operator replaced him tonight and gave up
    a Saturday shift because he is at his weekly maximum, and both approvals were saved.
    """
    sys.path.insert(0, str(VIDEO.parent))  # the project's tools
    try:
        import pandas  # noqa: F401  (the project's tools need it)
    except ImportError:  # another venv (voice_gemini import): ask the project's venv
        import subprocess
        out = subprocess.run([str(VIDEO.parent / ".venv" / "bin" / "python"), __file__,
                              "--midweek-check"], capture_output=True, text=True)
        if out.returncode:
            raise ValueError(out.stderr.strip().splitlines()[-1]) from None
        return int(out.stdout.strip())
    from tools.state import SchedulingState
    from tools.validate import before_cut

    cap = json.loads((VIDEO / "src" / "data" / "capture" / "midweek.json")
                     .read_text(encoding="utf-8"))
    today, now = cap["today"], cap["now_shift"]
    if len(cap["approved"]) != 2:
        raise ValueError("the narration says the week was approved before and after the call-off")
    state = SchedulingState.fresh()
    week = cap["approved"][-1]["week_start"]
    key = lambda a: (a["date"], a["shift"], a["skill"], a["employee_id"])  # noqa: E731
    base = {key(a) for a in state.current[week]}
    first, last = ({key(a) for a in ap["assignments"]} for ap in cap["approved"])
    if first != base:
        raise ValueError("the first approval should be the published week")
    removed, added = sorted(base - last), sorted(last - base)
    if any(before_cut(k[0], k[1], today, now) for k in removed + added):
        raise ValueError("the narration says nothing before the cut moved; something did")
    tonight = [k for k in added if (k[0], k[1], k[2]) == (today, now, "forklift")]
    if len(tonight) != 1:
        raise ValueError("the narration says one forklift operator took the shift")
    sub = tonight[0][3]
    gave_up = [k for k in removed if k[3] == sub]
    load = sum(1 for k in last if k[3] == sub)
    if not (len(gave_up) == 1 and gave_up[0][0] == week_dates_sat(week)
            and load == state.employee(sub)["max_shifts_per_week"]):
        raise ValueError("the narration says he gave up Saturday at his weekly maximum")
    cells = next(e for e in cap["events"] if e["kind"] == "changed_cells" and e["msg"] == 0)
    if len(cells["boxes"]) != len(removed):
        raise ValueError("the board highlights a different number of changes")
    return len(removed)


def week_dates_sat(week: str) -> str:
    from datetime import date, timedelta
    return (date.fromisoformat(week) + timedelta(days=6)).isoformat()


def midweek_text(n: int):
    """Fill a mid-week narration line; the claims are checked against the take first."""
    def fill(variants: dict) -> str:
        changes = midweek_check()
        return variants["template"].format(changes=masc_construct(changes)) if n else \
            variants["template"]
    return fill


FILL = {"eval": eval_text, "events": events_text,
        "midweek_1": midweek_text(0), "midweek_2": midweek_text(1)}


def scene_texts() -> dict[str, str]:
    """{scene_id: text with "[spoken|shown]" markup}, templates filled from the results."""
    scenes = json.loads((VIDEO / "narration.json").read_text(encoding="utf-8"))
    return {k: FILL[k](v) if isinstance(v, dict) else v for k, v in scenes.items()}


async def main() -> None:
    scenes = scene_texts()
    for scene_id in sys.argv[1:] or list(scenes):
        await narrate(scene_id, scenes[scene_id])


if __name__ == "__main__":
    if sys.argv[1:] == ["--midweek-check"]:
        print(midweek_check())
    else:
        asyncio.run(main())
