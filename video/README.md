# Demo video (Remotion)

The 3–5 minute demo video for the landing page, built in code so every frame can be re-rendered
when the app or the evaluation numbers change.

- **Animation and editing:** [Remotion](https://www.remotion.dev) (free license: team of 3).
- **Narration:** Gemini TTS (voice Puck) in Google AI Studio, all scenes read in ONE take (same voice and tempo throughout), split per scene by `tools/voice_gemini.py`; caption word timings come from Whisper (ivrit-ai) aligned to the script. `tools/narrate.py` (edge-tts, `he-IL-AvriNeural`) is the free fallback. The committed clips are one Puck take of the whole script (2026-12-27, `gemini-3.8-flash-tts`), at their original speed; the video is 4:55.
- **Scenes:** intro, rules, agent, live demo, no-solution case, architecture, evaluation, unexpected events and the classic CSP (phase 2), insights, outro.
- **Music:** "Corporate Ambient" by AtlasAudio, [Pixabay Content License](https://pixabay.com/service/license-summary/), not registered with YouTube Content ID. Not committed (the license forbids redistributing the file on its own): download it from https://pixabay.com/music/corporate-corporate-ambient-625699/ to `public/music/corporate-ambient.mp3`. It is ducked under the narration and restarts at the architecture chapter.
- **Data on screen:** the schedule, the evaluation and the monte carlo numbers are read from the repo (`data/`, `eval/results/`). The chosen model comes from `shown_models` in `config.toml`, the leader of the ranking from the weighted score; `narrate.py` refuses the `eval` text if they stop fitting its sentences. The holdout totals come from `eval/holdout_summary.toml`, and some totals in the text of the scenes were typed by hand and checked against the result files; check them again after a new evaluation.

## Rebuild

```bash
# from the repo root
.venv/bin/python video/tools/export_board.py           # real schedule + config values -> src/data/
.venv/bin/python video/tools/export_eval.py            # eval numbers (same code as the report) -> src/data/eval.json
python3 -m venv video/.venv-video && video/.venv-video/bin/pip install edge-tts==7.4.2 playwright==1.55.0 && video/.venv-video/bin/playwright install chromium
video/.venv-video/bin/python video/tools/capture_demo.py   # records the real app (needs the API key, ~4 requests per take)
video/.venv-video/bin/python video/tools/plan_shots.py     # capture logs -> shot timings + still frames
.venv/bin/python video/tools/voice_gemini.py script       # narration.json -> out/gemini_script.txt (paste into AI Studio, voice Puck, one run, fresh chat)
~/.cache/making-videos/venv/bin/python video/tools/voice_gemini.py import video/out/gemini_full.wav   # -> public/voice/*.mp3 + timings (needs faster-whisper)
# offline fallback: video/.venv-video/bin/python video/tools/narrate.py

cd video && npm ci
npx remotion studio                                     # preview
bash tools/render.sh out/video.mp4                      # full video + audio mastered to -16 LUFS
```

`out/` (rendered MP4s) and `public/capture/` (recordings) are not committed.
After a new evaluation run: `export_eval.py`, then a new Gemini take (`voice_gemini.py script` / `import`), then render. The numbers in the narration of `eval` and `events` are filled from `src/data/eval.json`; `narrate.py` refuses to fill `events` if the results no longer match its sentences.
