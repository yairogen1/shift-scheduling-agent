# Demo video (Remotion)

The 3–5 minute demo video for the landing page, built in code so every frame can be re-rendered
when the app or the evaluation numbers change.

- **Animation and editing:** [Remotion](https://www.remotion.dev) (free license: team of 3).
- **Narration:** `edge-tts`, voice `he-IL-AvriNeural`, with word timings for burned-in captions.
- **Data on screen:** read from the repo (`data/`, `eval/results/`), never typed by hand.

## Rebuild

```bash
# from the repo root
.venv/bin/python video/tools/export_board.py           # real schedule -> src/data/board.json
python3 -m venv video/.venv-video && video/.venv-video/bin/pip install edge-tts==7.4.2 playwright==1.55.0 && video/.venv-video/bin/playwright install chromium
video/.venv-video/bin/python video/tools/narrate.py       # narration.json -> public/voice/*.mp3 + timings

cd video && npm ci
npx remotion studio                                     # preview
npx remotion render Intro out/intro.mp4                 # render one scene
```

`out/` (rendered MP4s) is not committed.
