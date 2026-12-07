# Demo video (Remotion)

The 3–5 minute demo video for the landing page, built in code so every frame can be re-rendered
when the app or the evaluation numbers change.

- **Animation and editing:** [Remotion](https://www.remotion.dev) (free license: team of 3).
- **Narration:** `edge-tts`, voice `he-IL-AvriNeural`, with word timings for burned-in captions.
- **Music:** "Business Technology No Copyright" by MiroMaxMusic, [Pixabay Content License](https://pixabay.com/service/license-summary/), not registered with YouTube Content ID. Not committed (the license forbids redistributing the file on its own): download it from https://pixabay.com/music/corporate-business-technology-no-copyright-636611/ to `public/music/business-technology.mp3`. It is ducked under the narration and restarts at the architecture chapter.
- **Data on screen:** read from the repo (`data/`, `eval/results/`), never typed by hand.

## Rebuild

```bash
# from the repo root
.venv/bin/python video/tools/export_board.py           # real schedule + config values -> src/data/
.venv/bin/python video/tools/export_eval.py            # eval numbers (same code as the report) -> src/data/eval.json
python3 -m venv video/.venv-video && video/.venv-video/bin/pip install edge-tts==7.4.2 playwright==1.55.0 && video/.venv-video/bin/playwright install chromium
video/.venv-video/bin/python video/tools/capture_demo.py   # records the real app (needs the API key, ~4 requests per take)
video/.venv-video/bin/python video/tools/plan_shots.py     # capture logs -> shot timings + still frames
video/.venv-video/bin/python video/tools/narrate.py        # narration.json -> public/voice/*.mp3 + timings

cd video && npm ci
npx remotion studio                                     # preview
bash tools/render.sh out/video.mp4                      # full video + audio mastered to -16 LUFS
```

`out/` (rendered MP4s) and `public/capture/` (recordings) are not committed.
After a new evaluation run (e.g. R=3): `export_eval.py`, then `narrate.py eval`, then render.
