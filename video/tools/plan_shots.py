"""Turn a recorded take's event log into shot timings and still frames for the demo scenes.

Reads video/src/data/capture/<take>.json (written by capture_demo.py) and writes
video/src/data/shots/<take>.json with the key moments (typing, each tool step, answer,
confirm) and the step labels exactly as the app showed them. Also extracts still frames
from the recording into video/public/capture/<take>-<name>.jpg for freeze frames.
Run from the repo root:
    video/.venv-video/bin/python video/tools/plan_shots.py thursday friday
"""

import json
import re
import subprocess
import sys
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1]
STEP = re.compile(r"(?:check_circle|error)\s*\|\s*\|\s*(.+?)\s*\|\s*\|\s*— (complete|error)")
SUMMARY = re.compile(r"(\d+) צעדים · (\d+) שניות · (\d+) בקשות למודל")


def plan(take: str) -> None:
    meta = json.loads((VIDEO / "src/data/capture" / f"{take}.json").read_text(encoding="utf-8"))
    ev = meta["events"]
    first = {}
    for e in ev:
        first.setdefault(e["kind"], e)

    steps, seen = [], 0
    for e in ev:
        if e["kind"] != "assistant":
            continue
        labels = STEP.findall(e["text"].replace("\n", " | "))
        for label, state in labels[seen:]:
            steps.append({"t": e["t"], "label": label, "ok": state == "complete"})
        seen = max(seen, len(labels))

    answer_text = first.get("answer_text", {}).get("text", "")
    summary = SUMMARY.search(answer_text)
    shots = {
        "take": take,
        "request": meta["request"],
        "typeStart": first["type_start"]["t"],
        "typeEnd": first["type_end"]["t"],
        "submit": first["submit"]["t"],
        "steps": steps,
        "answer": first["answer"]["t"],
        "result": first["answer_text"]["t"],
        "confirm": first["confirm"]["t"] if "confirm" in first else None,
        "end": first["end"]["t"],
        "summary": dict(zip(["steps", "seconds", "requests"], map(int, summary.groups()),
                            strict=True)) if summary else None,
        "changedCells": first["changed_cells"].get("count", 0),
        "chatBox": first["chat_box"]["box"],
        "boardBox": first.get("board_box", {}).get("box"),
        "confirmBox": first.get("confirm_box", {}).get("box"),
        "changedBoxes": first["changed_cells"].get("boxes", []),
    }
    stills = {"start": 0.3, "typed": shots["submit"], "answer": shots["answer"] + 0.6,
              "result": shots["result"], "end": shots["end"] - 0.1}
    mp4 = VIDEO / "public/capture" / f"{take}.mp4"
    for name, t in stills.items():
        subprocess.run(["npx", "remotion", "ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}",
                        "-i", str(mp4), "-frames:v", "1", "-q:v", "2",
                        str(VIDEO / "public/capture" / f"{take}-{name}.jpg")],
                       cwd=VIDEO, check=True)
    shots["stills"] = stills
    out = VIDEO / "src/data/shots" / f"{take}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(shots, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{take}: {len(steps)} steps {[s['label'] for s in steps]}, summary {shots['summary']}")


if __name__ == "__main__":
    for take in sys.argv[1:] or ["thursday", "friday"]:
        plan(take)
