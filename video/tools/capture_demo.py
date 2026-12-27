"""Record the real app solving a task, for the demo scenes of the video.

Starts the Streamlit app, drives it with Playwright (types the request, waits for the agent,
optionally confirms the schedule) and records it with the Chrome DevTools screencast at 2x
pixel density, so the video can zoom into the board and still be sharp. Every UI change is
logged with its time, so the Remotion scene can place its overlays on the real events.

Each take is a real agent run against the configured model (a few OpenRouter requests).
Run from the repo root:
    video/.venv-video/bin/python video/tools/capture_demo.py thursday
Writes video/public/capture/<take>.mp4 (not committed) and video/src/data/capture/<take>.json.
"""

import asyncio
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
VIDEO = ROOT / "video"
PORT = 8502
URL = f"http://localhost:{PORT}"

TAKES = {
    # The app's "today" is 2027-01-03 (Sunday). Thursday 7/1 is solvable with two moves;
    # Friday 8/1 has no valid schedule without Dana (a forklift driver is missing).
    "thursday": {"text": "דנה כהן לא יכולה לעבוד ביום חמישי. תעדכן את הסידור.", "confirm": True},
    "friday": {"text": "תבטל את דנה ביום שישי ותבנה סידור מחדש.", "confirm": False},
    # Phase 2, the lecturer's case: the week's schedule is approved, and moments before the
    # evening shift a forklift operator calls off. The app's "now" is Wednesday 6/1 before the
    # evening shift (config today + now_shift), so Sunday-Tuesday and this morning already
    # happened and the solver keeps them. Checked with the solver alone (tests D09, DQ8): Omer
    # Shapira takes the evening and, at his weekly maximum, gives up Saturday night (2 changes).
    "midweek": {"today": "2027-01-06", "now_shift": "evening", "confirm_first": True,
                "confirm": True,
                "texts": ["רועי בן דוד התקשר עכשיו, "
                          "הוא לא יכול להגיע למשמרת הערב שמתחילה עוד מעט."]},
}
CONFIG = ROOT / "config.toml"
RUNTIME = ROOT / "data" / "runtime"  # where "אשר סידור" writes; the take's files are removed

# Every board cell with its day (the cell's --i), shift and box, for overlays on exact slots.
GRID_JS = """() => [...document.querySelectorAll('.board tbody tr')].flatMap((tr, r) =>
  [...tr.querySelectorAll('td')].map(td => { const b = td.getBoundingClientRect();
    return {day: +td.style.getPropertyValue('--i'),
            shift: ['morning', 'evening', 'night'][Math.floor(r / 3)],
            x: b.x, y: b.y, width: b.width, height: b.height}; }))"""
WORKING = "הסוכן עובד"


def start_app() -> subprocess.Popen:
    proc = subprocess.Popen(
        [str(ROOT / ".venv/bin/streamlit"), "run", "app.py", "--server.port", str(PORT),
         "--server.headless", "true", "--browser.gatherUsageStats", "false",
         "--client.toolbarMode", "viewer"],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(URL, timeout=1)
            return proc
        except OSError:
            time.sleep(0.5)
    proc.kill()
    raise RuntimeError("Streamlit did not start")


async def record(take: str) -> None:
    spec = TAKES[take]
    frames_dir = Path(tempfile.mkdtemp(prefix=f"capture-{take}-"))
    frames: list[tuple[float, Path]] = []
    events: list[dict] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(viewport={"width": 1920, "height": 1080},
                                        device_scale_factor=2, locale="he-IL")
        page = await ctx.new_page()
        await page.goto(URL)
        chat = page.locator('[data-testid="stChatInputTextArea"]')
        await chat.wait_for(timeout=60_000)
        await page.wait_for_timeout(3000)  # fonts, board and motion settle

        cdp = await ctx.new_cdp_session(page)

        async def on_frame(params: dict) -> None:
            path = frames_dir / f"{len(frames):06d}.jpg"
            path.write_bytes(base64.b64decode(params["data"]))
            frames.append((params["metadata"]["timestamp"], path))
            await cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})

        cdp.on("Page.screencastFrame", lambda p: asyncio.ensure_future(on_frame(p)))
        await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92,
                                                "maxWidth": 3840, "maxHeight": 2160})
        await page.wait_for_timeout(300)
        t0 = time.time()

        def mark(kind: str, **extra) -> None:
            events.append({"t": round(time.time() - t0, 3), "kind": kind, **extra})

        async def confirm(tag: int) -> None:
            button = page.get_by_role("button", name="אשר סידור")
            if await button.count() and not await button.is_enabled():
                mark("confirm_disabled", n=tag)
            elif await button.count():
                mark("confirm_box", box=await button.bounding_box(), n=tag)
                await button.hover()
                await page.wait_for_timeout(900)
                await button.click()
                mark("confirm", n=tag)
                await page.wait_for_timeout(3000)

        await page.wait_for_timeout(1500)
        mark("grid", cells=await page.evaluate(GRID_JS), msg=-1)
        if spec.get("confirm_first"):  # the week was approved before anything happened
            await confirm(0)
        texts = spec.get("texts") or [spec["text"]]
        for i, text in enumerate(texts):
            box = await chat.bounding_box()
            mark("chat_box", box=box, msg=i)
            await chat.click()
            mark("type_start", msg=i)
            await page.keyboard.type(text, delay=55)
            mark("type_end", msg=i)
            await page.wait_for_timeout(500)
            await page.keyboard.press("Enter")
            mark("submit", msg=i)

            # Log every change of the agent's live step list until the answer is drawn.
            last = None
            started = time.time()
            while time.time() - started < 240:
                msgs = page.locator('[data-testid="stChatMessage"]')
                text_now = (await msgs.last.inner_text()) if await msgs.count() else ""
                if text_now != last:
                    mark("assistant", text=text_now, msg=i)
                    last = text_now
                if (await msgs.count() >= 2 * (i + 1)
                        and WORKING not in await page.inner_text("body")):
                    break
                await page.wait_for_timeout(150)
            mark("answer", msg=i)
            await page.wait_for_timeout(2500)
            msgs = page.locator('[data-testid="stChatMessage"]')
            mark("answer_text", text=await msgs.last.inner_text(), msg=i)
            box = await msgs.last.bounding_box()
            mark("answer_box", box=box, msg=i)

            changed = page.locator(".board td.changed")
            mark("changed_cells", count=await changed.count(), msg=i,
                 boxes=[await changed.nth(k).bounding_box() for k in range(await changed.count())])
            board = page.locator(".board").first
            if await board.count():
                mark("board_box", box=await board.bounding_box(), msg=i)
                mark("grid", cells=await page.evaluate(GRID_JS), msg=i)
            await page.screenshot(path=str(VIDEO / "out" / f"capture-{take}-{i}.png"))
            if i + 1 < len(texts):
                await page.wait_for_timeout(1500)

        if spec["confirm"]:
            await confirm(1)
        await page.wait_for_timeout(1000)
        mark("end")
        await page.screenshot(path=str(VIDEO / "out" / f"capture-{take}-end.png"), full_page=True)
        await cdp.send("Page.stopScreencast")
        await browser.close()

    write_video(take, frames, frames_dir, t0, events, approved=take_approvals())


def write_video(take: str, frames: list, frames_dir: Path, t0: float, events: list,
                approved: list[dict] | None = None) -> None:
    """Turn the screencast frames (sent only when the screen changes) into a 30 fps MP4."""
    end = t0 + events[-1]["t"]
    frames = [(ts, p) for ts, p in frames if ts <= end + 0.5]
    lines = []
    for i, (ts, path) in enumerate(frames):
        nxt = frames[i + 1][0] if i + 1 < len(frames) else end
        lines += [f"file '{path}'", f"duration {max(nxt - ts, 0.001):.4f}"]
    lines.append(f"file '{frames[-1][1]}'")
    (frames_dir / "list.txt").write_text("\n".join(lines))
    out = VIDEO / "public" / "capture" / f"{take}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["npx", "remotion", "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(frames_dir / "list.txt"), "-r", "30", "-fps_mode", "cfr", "-pix_fmt", "yuv420p",
         "-c:v", "libx264", "-crf", "16", str(out)], cwd=VIDEO, check=True)
    first = frames[0][0] - t0  # video time 0 is the first frame
    for e in events:
        e["t"] = round(e["t"] - first, 3)
    spec = TAKES[take]
    meta = {"take": take, "today": spec.get("today"), "now_shift": spec.get("now_shift"),
            "requests": spec.get("texts") or [spec["text"]], "scale": 2, "events": events,
            "approved": approved or []}  # what "אשר סידור" saved, in order
    data = VIDEO / "src" / "data" / "capture" / f"{take}.json"
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(frames_dir)
    print(f"{take}: {len(frames)} frames, {events[-1]['t']:.1f}s -> {out.relative_to(ROOT)}")


_before_take: set[Path] = set()


def take_approvals() -> list[dict]:
    """The schedules approved during the take (read before they are removed)."""
    new = sorted(set(RUNTIME.glob("schedule_*.json")) - _before_take)
    return [json.loads(p.read_text(encoding="utf-8")) for p in new]


def main() -> None:
    original = CONFIG.read_text(encoding="utf-8")
    for take in sys.argv[1:] or list(TAKES):
        spec, config = TAKES[take], original
        # The app reads "now" from config.toml; restored right after the take.
        for key in ("today", "now_shift"):
            if spec.get(key):
                config = re.sub(rf'^{key} = ".*"$', f'{key} = "{spec[key]}"', config,
                                count=1, flags=re.M)
        CONFIG.write_text(config, encoding="utf-8")
        _before_take.clear()
        _before_take.update(RUNTIME.glob("schedule_*.json"))
        if _before_take:  # a new chat starts from an approved schedule: not the published one
            raise SystemExit(f"{RUNTIME} has approved schedules; move them away first")
        app = start_app()
        try:
            asyncio.run(record(take))
        finally:
            app.terminate()
            app.wait()
            CONFIG.write_text(original, encoding="utf-8")
            for path in set(RUNTIME.glob("schedule_*.json")) - _before_take:
                path.unlink()  # the take's approvals are kept in its JSON, not in the app


if __name__ == "__main__":
    main()
