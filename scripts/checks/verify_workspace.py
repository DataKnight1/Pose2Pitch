"""Exercise the redesigned workbench against the local processed matches."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import lab_url, open_legacy_view


def main() -> None:
    """Check the Lab layouts, roster search, time seeking and physical-demand table at five widths."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8076")
    args = parser.parse_args()
    output = Path(__file__).resolve().parents[2] / "outputs" / "ui"
    output.mkdir(parents=True, exist_ok=True)
    errors, checks = [], []
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(lab_url(args.url))
        page.locator("#bootOverlay").wait_for(state="hidden", timeout=90000)
        assert not page.locator("#performancePanel").is_visible()
        assert page.locator("#biomechanicsPanel").is_visible()  # ux_v2: the Lab workspace shows it with context
        assert page.locator("#playButton").bounding_box()["y"] < 930
        selected = page.locator("#selectedName").inner_text()
        page.locator("#playerSearch").fill("zzzznotaplayer")
        assert page.locator(".player-row").count() == 0
        assert page.locator("#selectedName").inner_text() == selected
        page.locator("#playerSearch").fill(selected)
        assert page.locator(".player-row").count() == 1
        page.locator("#playerSearch").fill("")
        assert page.locator(".player-row").count() > 10
        checks.append("roster search and empty state preserve selection")
        before_width = page.locator("#pitchCanvas").bounding_box()["width"]
        page.locator("#focusPitch").click()
        assert not page.locator("#rosterPanel").is_visible()
        assert page.locator("#pitchCanvas").bounding_box()["width"] > before_width
        page.keyboard.press("Escape")
        assert page.locator("#rosterPanel").is_visible()
        checks.append("pitch focus expands canvas and Escape restores the workspace")
        page.locator("#seekTime").fill("01:02")
        page.locator("#seekTime").press("Enter")
        page.wait_for_function(
            "Number(document.querySelector('#pitchCanvas').dataset.timestamp) === 62000", timeout=60000
        )
        page.locator("#seekTime").fill("12:99")
        page.locator("#seekTime").press("Enter")
        assert not page.locator("#seekTime").evaluate("el => el.validity.valid")
        page.locator("#seekTime").fill("00:01")
        page.locator("#seekTime").press("Enter")
        page.wait_for_function(
            "Number(document.querySelector('#pitchCanvas').dataset.timestamp) === 1000", timeout=60000
        )
        checks.append("direct time seeking and invalid-time validation")
        open_legacy_view(page, "metrics")
        page.wait_for_selector(".performance-row", timeout=60000)
        all_rows = page.locator(".performance-row").count()
        page.locator("#reviewTeam").select_option(index=1)
        assert 0 < page.locator(".performance-row").count() < all_rows
        page.locator("#reviewSearch").fill("zzzznotaplayer")
        assert page.locator(".performance-row").count() == 0
        assert "No players" in page.locator("#performanceRows").inner_text()
        page.locator("#reviewSearch").fill("")
        page.locator("#reviewTeam").select_option("")
        page.locator("#reviewSort").select_option("name")
        names = page.locator(".review-player b").all_text_contents()
        assert len(names) == all_rows
        assert names == page.evaluate("names => [...names].sort((a,b)=>a.localeCompare(b))", names)
        checks.append("physical demand filters, empty states, and alphabetical sorting")
        for width, height in [(1920, 1080), (1440, 1000), (1024, 768), (768, 1024), (375, 812)]:
            page.set_viewport_size({"width": width, "height": height})
            for view in ["match", "tactical", "player", "pose", "metrics"]:
                open_legacy_view(page, view)
                page.wait_for_timeout(150)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, view)
                controls = page.locator("button, select, h2, .player-identity, .view-toolbar")
                clipped = controls.evaluate_all("""els=>els.filter(el=>{
                    const r=el.getBoundingClientRect();
                    return r.width && r.height && el.scrollWidth>el.clientWidth+2;
                }).map(el=>el.id||el.className)""")
                assert not clipped, (width, view, clipped)
                if view == "match":
                    pitch_pixels = page.locator("#pitchCanvas").evaluate("""el => {
                        const {data} = el.getContext('2d').getImageData(0,0,el.width,el.height);
                        let green = 0;
                        for(let i=0;i<data.length;i+=4) {
                            if(data[i+1]>95 && data[i+1]>data[i]*1.2 && data[i+1]>data[i+2]*1.1) green++;
                        }
                        return green;
                    }""")
                    assert pitch_pixels > 1000, (width, "Pitch geometry is not visible")
                if view in ["match", "metrics", "pose"]:
                    page.evaluate("scrollTo(0,0)")
                    page.screenshot(path=str(output / f"workspace-{view}-{width}.png"), full_page=True)
            checks.append(f"{width}px: all views fit without clipped controls; pitch pixels present")
        assert not errors, errors
        browser.close()
    report = {"status": "passed", "checks": checks, "errors": errors}
    (output / "workspace-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
