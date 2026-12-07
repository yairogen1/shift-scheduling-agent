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

import edge_tts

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


def eval_text(variants: dict) -> str:
    """Fill the evaluation narration from src/data/eval.json (written by export_eval.py)."""
    ev = json.loads((VIDEO / "src" / "data" / "eval.json").read_text(encoding="utf-8"))
    chosen = next(m for m in ev["models"] if m["short"] == ev["chosen"])
    other = next(m for m in ev["models"] if m["short"] != ev["chosen"])
    runs = ev["runs_per_question"]
    ctx = {
        "n_questions": ev["n_questions"],
        "runs_text": "כל [שְׁאֵלָה|שאלה] פעם אחת" if runs == 1 else f"כל [שְׁאֵלָה|שאלה] {runs} פעמים",
        "chosen": chosen["spoken"], "chosen_c": chosen["c"], "chosen_n": chosen["n"],
        "other": other["spoken"], "other_c": other["c"], "other_n": other["n"],
        "speedup": f"{ev['speedup']:g}",  # 2.0 -> "2"
    }
    return variants["overlap" if ev["overlap"] else "clear"].format(**ctx)


async def main() -> None:
    scenes = json.loads((VIDEO / "narration.json").read_text(encoding="utf-8"))
    wanted = sys.argv[1:] or list(scenes)
    for scene_id in wanted:
        text = scenes[scene_id]
        await narrate(scene_id, eval_text(text) if isinstance(text, dict) else text)


if __name__ == "__main__":
    asyncio.run(main())
