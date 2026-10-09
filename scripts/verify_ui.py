"""Verify the running dashboard with Chromium, without Node/npm.

Run: python scripts/verify_ui.py --url http://127.0.0.1:8073
Screenshots and a JSON report are written to artifacts/ui/.
"""
import argparse
import json
import math
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8073")
    args = parser.parse_args()
    output = Path(__file__).resolve().parents[1] / "artifacts" / "ui"
    output.mkdir(parents=True, exist_ok=True)
    errors, failures = [], []
    report = {"url": args.url, "checks": [], "errors": errors, "failed_requests": failures}
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("response", lambda response: failures.append({"url": response.url, "status": response.status})
                if response.status >= 400 and "/assets/teams/" not in response.url and "favicon" not in response.url else None)
        page.goto(args.url)
        page.locator("#bootOverlay").wait_for(state="hidden", timeout=60000)
        page.wait_for_function("document.querySelector('#poseCanvas').dataset.poseRenderer === 'three'")
        pose_start = math.ceil(int(page.locator('#pitchCanvas').get_attribute('data-pose-timestamp')) / 200) * 200
        page.locator("#playButton").click()
        page.wait_for_function("!document.querySelector('#matchClock').textContent.startsWith('00:00')", timeout=15000)
        page.locator("#playButton").click()
        paused = page.locator("#matchClock").inner_text()
        page.wait_for_timeout(1200)
        assert page.locator("#matchClock").inner_text() == paused
        report["checks"].append("play advances; pause holds")

        def seek(value):
            target = page.locator("#timelineSlider").evaluate("""(el, value) => {
                const target=Number(el.min)+value/1000*(Number(el.max)-Number(el.min));
                el.value=target;el.dispatchEvent(new Event('input',{bubbles:true}));
                el.dispatchEvent(new Event('change',{bubbles:true}));return Number(el.value);
            }""", value)
            page.wait_for_function("target => Math.abs(Number(document.querySelector('#pitchCanvas').dataset.timestamp)-target)<=100", arg=target, timeout=60000)

        seek(999)
        assert int(page.locator("#matchClock").inner_text().split(":")[0]) > 90
        seek(0)
        page.wait_for_function("document.querySelector('#poseCanvas').dataset.poseStatus === 'missing'", timeout=30000)
        max_time = int(page.locator('#timelineSlider').get_attribute('max'))
        seek(pose_start / max_time * 1000)
        page.wait_for_function("document.querySelector('#poseCanvas').dataset.poseStatus === 'available'", timeout=30000)
        report["checks"].append("seek near final minute, honest missing kickoff pose, and return to first measured pose")

        for view in ["match", "tactical", "player", "pose", "metrics"]:
            page.locator(f'[data-dashboard-view="{view}"]').click()
            assert page.locator("#dashboard").get_attribute("data-active-view") == view
            assert page.locator("#matchPanel").is_visible()
            assert page.locator("#playButton").is_visible()
        page.locator('[data-dashboard-view="match"]').click()
        pitch_images = []
        for view in ["3d", "2d", "pov"]:
            page.locator(f'[data-view="{view}"]').click()
            pitch_images.append(page.locator("#pitchCanvas").evaluate("el => el.toDataURL()"))
        assert len(set(pitch_images)) == 3
        page.locator('[data-view="3d"]').click()
        assert page.locator('#pitchCanvas').get_attribute('data-match-renderer') == 'three'
        pitch = page.locator('#pitchCanvas')
        before = pitch.evaluate('el => el.toDataURL()')
        page.locator('#cameraPreset').select_option('top')
        assert pitch.evaluate('el => el.toDataURL()') != before
        page.locator('#cameraPreset').select_option('broadcast')
        report['checks'].append('Three.js pitch and camera presets render')
        for layer in ["speed", "possession", "detection", "tracking"]:
            button = page.locator(f'[data-layer="{layer}"]')
            button.click()
            assert button.get_attribute("aria-pressed") == "true"
        report["checks"].append("match camera modes render; layer controls select")
        page.locator('[data-dashboard-view="pose"]').click()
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

        page.locator('[data-dashboard-view="match"]').click()
        event = page.locator("#eventStream [data-timestamp]").first
        event_timestamp = int(event.get_attribute("data-timestamp"))
        event.click()
        page.wait_for_function("ts => Math.abs(Number(document.querySelector('#pitchCanvas').dataset.timestamp)-ts) <= 100", arg=event_timestamp)
        seek(pose_start / max_time * 1000)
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
