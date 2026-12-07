#!/usr/bin/env bash
# Render the full video and master its audio to -16 LUFS (true peak -1.5 dB), the usual level
# for online video; the raw mix sits around -21 dB RMS and YouTube does not boost quiet audio.
# Usage (from video/): bash tools/render.sh [out/video.mp4]
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-out/video.mp4}"
RAW="out/.raw-$(basename "$OUT")"

test -f public/music/business-technology.mp3 || { echo "missing music, see README" >&2; exit 1; }
npx remotion render Main "$RAW" --log=error
npx remotion ffmpeg -y -loglevel error -i "$RAW" -c:v copy \
  -af "loudnorm=I=-16:TP=-1.5:LRA=11" -ar 48000 -c:a aac -b:a 192k "$OUT"
rm -f "$RAW"
echo "rendered $OUT"
