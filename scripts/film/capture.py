"""Capture smooth frame sequences of the Pose2Pitch demo with Chromium virtual time.

The demo is booted once from its landing page. Each shot then sets its route and runs its setup in
real time, pauses virtual time and advances it one output frame at a time, saving a JPEG per frame.
Rendering speed therefore never affects motion.

    python capture_vt.py <portal index.html> <shots.json> <out dir> [shot names...]
"""

from __future__ import annotations

import argparse
import base64
import json
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import CDPSession, Page

FPS: int = 30
WIDTH: int = 1920
HEIGHT: int = 1080
EXPIRED: list[int] = [0]


def advance(cdp: CDPSession, page: Page, ms: float) -> None:
    """Advance virtual time by `ms` and wait until the budget has been spent."""
    before: int = EXPIRED[0]
    cdp.send("Emulation.setVirtualTimePolicy", {"policy": "advance", "budget": ms})
    deadline: float = time.time() + 30
    while EXPIRED[0] == before and time.time() < deadline:
        page.wait_for_timeout(5)


def run_actions(page: Page, actions: list[dict[str, object]]) -> None:
    """Run real-time setup steps: click, press, eval, wait_for."""
    for step in actions:
        kind: object = step.get("do")
        target: str = str(step.get("target", ""))
        if kind == "click":
            page.locator(target).first.click()
        elif kind == "press":
            page.keyboard.press(target)
        elif kind == "eval":
            page.evaluate(target)
        elif kind == "wait_for":
            page.wait_for_selector(target, timeout=180_000)
        page.wait_for_timeout(int(str(step.get("ms", 600))))


def frames_to(page: Page, cdp: CDPSession, folder: Path, count: int, first: str = "") -> None:
    """Pause virtual time, optionally run `first` as script, then save `count` frames."""
    cdp.send("Emulation.setVirtualTimePolicy", {"policy": "pause"})
    if first:
        page.evaluate(first)
    for index in range(count):
        advance(cdp, page, 1000 / FPS)
        data: dict[str, object] = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 94})
        (folder / f"{index:05d}.jpg").write_bytes(base64.b64decode(str(data["data"])))
    cdp.send("Emulation.setVirtualTimePolicy", {"policy": "advance"})


def main() -> None:
    """Boot the demo, then capture every requested shot from the shot list in order."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("portal", type=Path, help="built portal-dist/index.html")
    parser.add_argument("shots", type=Path, help="shot list (shots.json)")
    parser.add_argument("out", type=Path, help="folder for the frame sequences")
    parser.add_argument("only", nargs="*", help="capture only these shot names")
    args: argparse.Namespace = parser.parse_args()
    portal: Path = args.portal.resolve()
    shots: list[dict[str, object]] = json.loads(args.shots.read_text(encoding="utf-8"))
    out: Path = args.out
    only: set[str] = set(args.only)
    from playwright.sync_api import sync_playwright  # film-only dependency, loaded after --help

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"])
        page: Page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
        page.on("pageerror", lambda error: print("pageerror:", error, flush=True))
        cdp: CDPSession = page.context.new_cdp_session(page)
        cdp.on("Emulation.virtualTimeBudgetExpired", lambda _event: EXPIRED.__setitem__(0, EXPIRED[0] + 1))
        page.goto(portal.as_uri())
        page.wait_for_timeout(2500)
        booted: bool = False
        for shot in shots:
            name: str = str(shot["name"])
            if only and name not in only:
                continue
            folder: Path = out / name
            folder.mkdir(parents=True, exist_ok=True)
            for old in folder.glob("*.jpg"):
                old.unlink()
            count: int = round(float(str(shot["seconds"])) * FPS)
            if shot.get("flight"):
                page.goto(portal.as_uri())
                page.wait_for_timeout(2500)
                frames_to(page, cdp, folder, count, "document.getElementById('playDemo').click()")
                page.wait_for_selector("#arenaStage[data-sample]", timeout=180_000)
                booted = True
            else:
                if not booted:
                    page.click("#playDemo")
                    page.wait_for_selector("#arenaStage[data-sample]", timeout=180_000)
                    page.wait_for_timeout(3000)
                    booted = True
                route: object = shot.get("route")
                if route:
                    page.evaluate(f"location.hash = {json.dumps(str(route))}")
                    page.wait_for_timeout(int(str(shot.get("settle_ms", 5000))))
                actions: object = shot.get("actions", [])
                run_actions(page, actions if isinstance(actions, list) else [])
                if shot.get("still"):
                    page.screenshot(path=str(folder / "00000.jpg"), type="jpeg", quality=94)
                else:
                    frames_to(page, cdp, folder, count, str(shot.get("start", "")))
            print(f"{name}: {count} frames", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
