"""Narration from ONE Gemini TTS take (Google AI Studio), split into the per-scene clips.

Why one take: every clip then has the same voice, tempo and loudness, and a single run in a
fresh AI Studio chat avoids the invented speech that re-runs can produce.

    # 1. text to paste into AI Studio (one paragraph per scene, in video order)
    .venv/bin/python video/tools/voice_gemini.py script
    # 2. after downloading the take to video/out/gemini_full.wav:
    $PY video/tools/voice_gemini.py import video/out/gemini_full.wav
    # some scenes only (a second take, same voice and style): add --only id1,id2 to both

`import` needs faster-whisper and ffmpeg (the making-videos skill venv: ~/.cache/making-videos).
It transcribes the whole take with word timestamps (ivrit-ai Whisper), aligns the transcript
to the whole script (captions keep the script's spelling; whisper only gives the times), cuts
the take at the paragraph boundaries (pauses alone were not reliable: Gemini pauses inside
paragraphs as long as between them), and writes the same files as narrate.py:
  public/voice/<scene_id>.mp3, src/data/voice/<scene_id>.json
It prints the transcript of every clip next to the script, so misread words can be found.
"""

import difflib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from narrate import NIQQUD, VIDEO, scene_texts, split_markup  # noqa: E402

VOICE = "gemini-flash-tts Puck (AI Studio)"
FFMPEG = os.path.expanduser("~/.cache/making-videos/bin/ffmpeg")
WHISPER = "ivrit-ai/whisper-large-v3-turbo-ct2"
SCRIPT_OUT = VIDEO / "out" / "gemini_script.txt"
STYLE = ("Read in natural native Israeli Hebrew, calm and conversational, like a student "
         "presenting their project to a lecturer. Read the text word for word, do not add or "
         "skip anything. Pause about one and a half seconds between paragraphs.")


def norm(word: str) -> str:
    """Comparable form of a word: no niqqud, punctuation, maqaf or geresh."""
    return re.sub(r"[^\w]", "", NIQQUD.sub("", word)).lower()


def align(shown: list[str], heard: list[dict]) -> list[dict]:
    """Give every shown word a time span taken from the whisper words it matches.

    Equal words copy the whisper times; a replaced or missing run (numbers read as words,
    a misheard word) is spread over the time of the whisper run it replaces, by length.
    """
    a, b = [norm(w) for w in shown], [norm(h["text"]) for h in heard]
    out: list[dict | None] = [None] * len(shown)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out[i1 + k] = {"startMs": heard[j1 + k]["startMs"], "endMs": heard[j1 + k]["endMs"]}
        elif i2 > i1:  # "replace" or "delete": script words whisper heard differently or not
            if j2 > j1:
                t0, t1 = heard[j1]["startMs"], heard[j2 - 1]["endMs"]
            else:  # whisper heard nothing for these words: squeeze them between neighbours
                t0 = heard[j1 - 1]["endMs"] if j1 > 0 else 0
                t1 = heard[j1]["startMs"] if j1 < len(heard) else t0 + 300 * (i2 - i1)
            lens = [max(len(x), 1) for x in a[i1:i2]]
            pos = t0
            for k, n in enumerate(lens):
                d = (t1 - t0) * n / sum(lens)
                out[i1 + k] = {"startMs": round(pos), "endMs": round(pos + d)}
                pos += d
    matched = sum(len(x) for x in [a[o.a:o.a + o.size] for o in sm.get_matching_blocks()])
    return [{"text": w, **t} for w, t in zip(shown, out, strict=True)], matched / max(len(a), 1)


def wanted(only: list[str] | None) -> dict[str, str]:
    texts = scene_texts()
    if only:
        missing = set(only) - set(texts)
        if missing:
            raise SystemExit(f"unknown scene ids: {sorted(missing)}")
        texts = {k: v for k, v in texts.items() if k in only}
    return texts


def script(only: list[str] | None = None) -> None:
    texts = wanted(only)
    paras = [split_markup(t)[0] for t in texts.values()]
    SCRIPT_OUT.parent.mkdir(parents=True, exist_ok=True)
    SCRIPT_OUT.write_text("\n\n".join(paras) + "\n", encoding="utf-8")
    print(f"style: {STYLE}\n\n{len(paras)} paragraphs -> {SCRIPT_OUT}")
    print(f"words: {sum(len(p.split()) for p in paras)}")


def import_take(full: Path, only: list[str] | None = None) -> None:
    from faster_whisper import WhisperModel

    texts = wanted(only)
    shown = {sid: split_markup(t)[1].split() for sid, t in texts.items()}
    model = WhisperModel(WHISPER, device="cpu", compute_type="int8")
    segs, info = model.transcribe(str(full), language="he", word_timestamps=True, beam_size=5)
    heard = [{"text": w.word.strip(), "startMs": round(w.start * 1000),
              "endMs": round(w.end * 1000)} for sg in segs for w in sg.words]
    # Align the whole script at once, then cut the take at the paragraph boundaries.
    flat = [w for ws in shown.values() for w in ws]
    words, ratio = align(flat, heard)
    print(f"take {info.duration:.1f}s, {len(heard)} words heard, {ratio:.0%} of script matched")
    spans, k = {}, 0
    for sid, ws in shown.items():
        spans[sid] = words[k:k + len(ws)]
        k += len(ws)
    ids = list(spans)
    total_ms = round(info.duration * 1000)
    audio_dir, timing_dir = VIDEO / "public" / "voice", VIDEO / "src" / "data" / "voice"
    for i, sid in enumerate(ids):
        ws = spans[sid]
        prev_end = spans[ids[i - 1]][-1]["endMs"] if i else 0
        next_start = spans[ids[i + 1]][0]["startMs"] if i + 1 < len(ids) else total_ms
        a = max(ws[0]["startMs"] - 120, (prev_end + ws[0]["startMs"]) // 2)
        b = min(ws[-1]["endMs"] + 250, (ws[-1]["endMs"] + next_start) // 2)
        clip_words = [{"text": w["text"], "startMs": w["startMs"] - a, "endMs": w["endMs"] - a}
                      for w in ws]
        subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", f"{a / 1000:.3f}",
                        "-to", f"{b / 1000:.3f}", "-i", str(full), "-ar", "48000", "-ac", "1",
                        "-codec:a", "libmp3lame", "-b:a", "192k",
                        str(audio_dir / f"{sid}.mp3")], check=True)
        said = " ".join(h["text"] for h in heard if a <= h["startMs"] < b)
        _, sub_ratio = align(shown[sid], [h for h in heard if a <= h["startMs"] < b])
        spoken, text, _ = split_markup(texts[sid])
        timing = {"voice": VOICE, "text": text, "spoken": spoken, "words": clip_words,
                  "heard": said, "match": round(sub_ratio, 3), "endMs": clip_words[-1]["endMs"]}
        (timing_dir / f"{sid}.json").write_text(
            json.dumps(timing, ensure_ascii=False, indent=1), encoding="utf-8")
        flag = "" if sub_ratio >= 0.9 else "   <-- CHECK"
        print(f"\n== {sid}: {(b - a) / 1000:.1f}s clip, {sub_ratio:.0%} matched{flag}")
        print(f"   script: {text}\n   heard:  {said}")


if __name__ == "__main__":
    args = sys.argv[1:]
    only = None
    if "--only" in args:  # re-record some scenes: --only midweek_1,events
        i = args.index("--only")
        only, args = args[i + 1].split(","), args[:i] + args[i + 2:]
    if args[:1] == ["script"]:
        script(only)
    elif args[:1] == ["import"] and len(args) == 2:
        import_take(Path(args[1]), only)
    else:
        raise SystemExit(__doc__)
