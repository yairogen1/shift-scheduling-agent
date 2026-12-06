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
}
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

        await page.wait_for_timeout(1500)
        box = await chat.bounding_box()
        mark("chat_box", box=box)
        await chat.click()
        mark("type_start")
        await page.keyboard.type(spec["text"], delay=55)
        mark("type_end")
        await page.wait_for_timeout(500)
        await page.keyboard.press("Enter")
        mark("submit")

        # Log every change of the agent's live step list until the answer is drawn.
        last = None
        started = time.time()
        while time.time() - started < 240:
            msgs = page.locator('[data-testid="stChatMessage"]')
            text = (await msgs.last.inner_text()) if await msgs.count() else ""
            if text != last:
                mark("assistant", text=text)
                last = text
            if await msgs.count() >= 2 and WORKING not in await page.inner_text("body"):
                break
            await page.wait_for_timeout(150)
        mark("answer")
        await page.wait_for_timeout(2500)
        msgs = page.locator('[data-testid="stChatMessage"]')
        mark("answer_text", text=await msgs.last.inner_text())

        changed = page.locator(".board td.changed")
        mark("changed_cells", count=await changed.count(),
             boxes=[await changed.nth(i).bounding_box() for i in range(await changed.count())])
        board = page.locator(".board").first
        if await board.count():
            mark("board_box", box=await board.bounding_box())

        if spec["confirm"]:
            button = page.get_by_role("button", name="אשר סידור")
            if await button.count() and not await button.is_enabled():
                mark("confirm_disabled")
            elif await button.count():
                mark("confirm_box", box=await button.bounding_box())
                await button.hover()
                await page.wait_for_timeout(900)
                await button.click()
                mark("confirm")
                await page.wait_for_timeout(3000)
        await page.wait_for_timeout(1000)
        mark("end")
        await page.screenshot(path=str(VIDEO / "out" / f"capture-{take}-end.png"), full_page=True)
        await cdp.send("Page.stopScreencast")
        await browser.close()

    write_video(take, frames, frames_dir, t0, events)


def write_video(take: str, frames: list, frames_dir: Path, t0: float, events: list) -> None:
    """Turn the screencast frames (sent only when the screen changes) into a 30 fps MP4."""
    end = t0 + events[-1]["t"]
    frames = [(ts, p) for ts, p in frames if ts <= end + 0.5]
    lines = []
    for i, (ts, path) in enumerate(frames):
        nxt = frames[i + 1][0] if i + 1 < len(frames) else end
        lines += [f"file '{path}'", f"duration {max(nxt - ts, 1 / 30):.4f}"]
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
    meta = {"take": take, "request": TAKES[take]["text"], "scale": 2, "events": events}
    data = VIDEO / "src" / "data" / "capture" / f"{take}.json"
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(frames_dir)
    print(f"{take}: {len(frames)} frames, {events[-1]['t']:.1f}s -> {out.relative_to(ROOT)}")


def main() -> None:
    takes = sys.argv[1:] or list(TAKES)
    app = start_app()
    try:
        for take in takes:
            asyncio.run(record(take))
    finally:
        app.terminate()


if __name__ == "__main__":
    main()
