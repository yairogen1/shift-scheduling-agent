"""Speed up the narration clips and their word timings by the same factor, without a new take.

The video must stay within 5 minutes (guidelines, section 6). Clips that already have a "tempo"
are skipped, so it is safe to run again after narrate.py replaced some of them. From video/:
    python3 tools/speed_up.py 1.12
"""

import json
import subprocess
import sys
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1]


def main(tempo: float) -> None:
    total = 0
    for path in sorted((VIDEO / "src" / "data" / "voice").glob("*.json")):
        timing = json.loads(path.read_text(encoding="utf-8"))
        if "tempo" not in timing:
            clip = VIDEO / "public" / "voice" / f"{path.stem}.mp3"
            out = clip.with_suffix(".tmp.mp3")
            subprocess.run(["npx", "remotion", "ffmpeg", "-y", "-loglevel", "error", "-i",
                            str(clip), "-filter:a", f"atempo={tempo}", "-b:a", "96k", str(out)],
                           check=True, cwd=VIDEO)
            out.replace(clip)
            for w in timing["words"]:
                w["startMs"], w["endMs"] = round(w["startMs"] / tempo), round(w["endMs"] / tempo)
            timing["endMs"], timing["tempo"] = round(timing["endMs"] / tempo), tempo
            path.write_text(json.dumps(timing, ensure_ascii=False, indent=1), encoding="utf-8")
        total += timing["endMs"]
    print(f"narration: {total / 1000:.1f}s")


if __name__ == "__main__":
    main(float(sys.argv[1]))
