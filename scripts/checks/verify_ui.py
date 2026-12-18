"""Verify the running dashboard with Chromium, without Node/npm.

Run: python scripts/checks/verify_ui.py --url http://127.0.0.1:8073
Screenshots and a JSON report are written to outputs/ui/.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import Page, sync_playwright
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import LEGACY_VIEWS, lab_url, open_legacy_view


def select_player_with_pose(page: Page) -> bool:
    """Select the first roster player (either team) whose measured pose renders at this time.

    With only the official one-phase pose sample, the default player may have no pose there.
    """
    for team in page.locator("#teamFilter option").evaluate_all("els => els.map(el => el.value)"):
        page.locator("#teamFilter").select_option(team)
        for i in range(page.locator("#playerList .player-row").count()):
            page.locator("#playerList .player-row").nth(i).click()
            try:
                page.wait_for_function(
                    "document.querySelector('#poseCanvas').dataset.poseStatus === 'available'", timeout=2500
                )
                return True
            except Exception:
                continue
    return False


def main() -> None:
    """Check the Research Lab workspace: playback, seeking, views, 3D controls and layouts at three widths."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8073")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / "outputs" / "ui")
    args = parser.parse_args()
    output = args.out
    output.mkdir(parents=True, exist_ok=True)
    errors, failures = [], []
    report = {"url": args.url, "checks": [], "errors": errors, "failed_requests": failures}
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "response",
            lambda response: failures.append({"url": response.url, "status": response.status})
            if response.status >= 400
            and "/assets/teams/" not in response.url
            and "/assets/common/no-photo.png" not in response.url
            and "favicon" not in response.url
            else None,
        )
        page.goto(lab_url(args.url))
        page.locator("#bootOverlay").wait_for(state="hidden", timeout=60000)
        page.wait_for_function("document.querySelector('#poseCanvas').dataset.poseRenderer === 'three'")
        # A 10 Hz pitch frame can precede the first 25 Hz pose observation (e.g. 400 vs 440 ms).
        # Keep the exact pose playback clock from metadata, rather than rounding it through the tracking slider.
        match_id = page.locator("#matchSelect").input_value()
        meta = page.request.get(f"{args.url.rstrip('/')}/api/matches/{match_id}/meta").json()
        pose_start = int(meta["first_pose_clock_ms"])
        page.locator("#playButton").click()
        page.wait_for_function("!document.querySelector('#matchClock').textContent.startsWith('00:00')", timeout=15000)
        page.locator("#playButton").click()
        paused = page.locator("#matchClock").inner_text()
        page.wait_for_timeout(1200)
        assert page.locator("#matchClock").inner_text() == paused
        report["checks"].append("play advances; pause holds")
        page.set_viewport_size({"width": 390, "height": 844})
        page.locator("#menuToggle").click()
        menu_clock = page.locator("#pitchCanvas").get_attribute("data-clock")
        page.locator('#mobileMenu a[data-route="arena"]').focus()
        page.keyboard.press("ArrowRight")
        assert page.locator("#pitchCanvas").get_attribute("data-clock") == menu_clock
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1440, "height": 1000})
        report["checks"].append("mobile navigation isolates keyboard input from the paused Lab clock")

        def seek(value: float) -> None:
            """Move the timeline slider to `value` per mille of its range and wait for the pitch to redraw."""
            target = page.locator("#timelineSlider").evaluate(
                """(el, value) => {
                const target=Number(el.min)+value/1000*(Number(el.max)-Number(el.min));
                el.value=target;el.dispatchEvent(new Event('input',{bubbles:true}));
                el.dispatchEvent(new Event('change',{bubbles:true}));return Number(el.value);
            }""",
                value,
            )
            page.wait_for_function(
                "target => Math.abs(Number(document.querySelector('#pitchCanvas').dataset.clock)-target)<=100",
                arg=target,
                timeout=60000,
            )

        def seek_pose_start() -> None:
            """Use the existing Lab focus route to restore the exact, period-aware pose observation clock."""
            page.evaluate(
                """({match, clock}) => { location.hash = `#/lab/replay?match=${match}&clock=${clock}`; }""",
                {"match": match_id, "clock": pose_start},
            )
            page.wait_for_function(
                "target => Math.abs(Number(document.querySelector('#pitchCanvas').dataset.clock)-target)<=100",
                arg=pose_start,
                timeout=60000,
            )

        seek(999)
        assert int(page.locator("#matchClock").inner_text().split(":")[0]) > 90
        seek(0)
        page.wait_for_function("document.querySelector('#poseCanvas').dataset.poseStatus === 'missing'", timeout=30000)
        seek_pose_start()
        if not select_player_with_pose(page):
            raise AssertionError("no roster player shows a measured pose at the first pose timestamp")
        report["checks"].append(
            "seek near final minute, honest missing kickoff pose, and return to first measured pose"
        )

        for view in ["match", "tactical", "player", "pose", "metrics"]:
            open_legacy_view(page, view)
            assert page.locator("#dashboard").get_attribute("data-active-view") == LEGACY_VIEWS[view]
            if LEGACY_VIEWS[view] == "workspace":
                assert page.locator("#matchPanel").is_visible()
                assert page.locator("#playButton").is_visible()
            else:
                assert page.locator("#performancePanel").is_visible()
        open_legacy_view(page, "match")
        pitch_images = []
        for view in ["3d", "2d", "pov"]:
            page.locator(f'[data-view="{view}"]').click()
            pitch_images.append(page.locator("#pitchCanvas").evaluate("el => el.toDataURL()"))
        assert len(set(pitch_images)) == 3
        page.locator('[data-view="3d"]').click()
        assert page.locator("#pitchCanvas").get_attribute("data-match-renderer") == "three"
        pitch = page.locator("#pitchCanvas")
        before = pitch.evaluate("el => el.toDataURL()")
        page.locator("#cameraPreset").select_option("top")
        assert pitch.evaluate("el => el.toDataURL()") != before
        page.locator("#cameraPreset").select_option("broadcast")
        report["checks"].append("Three.js pitch and camera presets render")
        for layer in ["speed", "possession", "detection", "tracking"]:
            button = page.locator(f'[data-layer="{layer}"]')
            button.click()
            assert button.get_attribute("aria-pressed") == "true"
        report["checks"].append("match camera modes render; layer controls select")
        open_legacy_view(page, "pose")
        for group in ["selected", "biomechanics"]:
            tabs = page.locator(f'[data-tab-group="{group}"] [data-panel-target]')
            for i in range(tabs.count()):
                tab = tabs.nth(i)
                tab.click()
                assert page.locator("#" + tab.get_attribute("data-panel-target")).is_visible()
                assert tab.get_attribute("aria-selected") == "true"
            tabs.first.click()
        report["checks"].append("all navigation views and subtabs switch content")

        canvas = page.locator("#poseCanvas")
        preset_images = []
        for preset in ["3d", "front", "side", "top"]:
            page.locator(f'[data-pose-view="{preset}"]').click()
            preset_images.append(canvas.evaluate("el => el.toDataURL()"))
        assert len(set(preset_images)) == 4
        page.locator('[data-pose-view="3d"]').click()
        canvas.scroll_into_view_if_needed()
        before = canvas.evaluate("el => el.toDataURL()")
        rect = canvas.bounding_box()
        page.mouse.move(rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2)
        page.mouse.down()
        page.mouse.move(rect["x"] + rect["width"] / 2 + 70, rect["y"] + rect["height"] / 2 + 30, steps=8)
        page.mouse.up()
        assert canvas.evaluate("el => el.toDataURL()") != before
        page.locator('[data-pose-view="3d"]').click()
        report["checks"].append("3D presets and orbit change rendered pixels")

        open_legacy_view(page, "match")
        event = page.locator("#eventStream [data-clock]:not([data-clock=''])").first
        event_clock = int(event.get_attribute("data-clock"))
        event.click()
        page.wait_for_function(
            "ts => Math.abs(Number(document.querySelector('#pitchCanvas').dataset.clock)-ts) <= 100", arg=event_clock
        )
        seek_pose_start()
        report["checks"].append("event row seeks to its timestamp")

        for width, height in [(1440, 1000), (768, 1024), (375, 812)]:
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(200)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Overflow at {width}px"
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=str(output / f"dashboard-{width}.png"), full_page=True)
            canvas.screenshot(path=str(output / f"pose-{width}.png"))
            pixels = canvas.evaluate("""el => {
              const c=el.getContext('2d'), {data,width,height}=c.getImageData(0,0,el.width,el.height);
              let colored=0;
              for(let y=40;y<height-50;y++)for(let x=10;x<width-10;x++){
                const i=(y*width+x)*4;
                if((data[i]>140&&data[i]>data[i+1]*1.15)||(data[i+1]>120&&data[i+1]>data[i]*1.3))colored++;
              }
              return colored;
            }""")
            assert pixels > 100, f"Missing pose geometry at {width}px"
            report["checks"].append(f"{width}px: no horizontal overflow; pose has visible geometry")
        assert not errors, errors
        assert not failures, failures
        browser.close()
    report["status"] = "passed"
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
