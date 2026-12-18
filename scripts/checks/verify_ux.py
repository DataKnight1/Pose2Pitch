"""Live verification of the insight-first experience (ux_v2, docs/user-guide.md) with Chromium.

Run against a running server with the processed store:
    python scripts/checks/verify_ux.py --url http://127.0.0.1:8000

It walks the analyst task end to end (Insights -> featured episode -> five steps ->
evidence -> Research Lab and back), checks layout at 1440/768/375 px, reduced motion,
playback frame rate and episode latency, and writes curated screenshots plus a JSON
report to outputs/ui/ux_v2/. Optional photo/logo assets may be absent (fallbacks).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OPTIONAL = ("/assets/teams/", "/assets/common/no-photo.png", "favicon")


def unnamed_controls(page: Page) -> list[str]:
    """Visible buttons/links without an accessible name (text, aria-label or title)."""
    return page.evaluate("""() => [...document.querySelectorAll('button, a[href], [role=tab], [role=slider]')]
      .filter(el => el.checkVisibility({visibilityProperty: true}))
      .filter(el => !(el.innerText || '').trim() && !el.getAttribute('aria-label') && !el.getAttribute('title'))
      .map(el => el.id || el.className || el.tagName)""")


def main() -> int:
    """Walk the insight-first task path, measure playback and latency, and save curated screenshots."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", default=str(ROOT / "outputs" / "ui" / "ux_v2"))
    args = parser.parse_args()
    base = args.url.rstrip("/")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"url": base, "checks": [], "metrics": {}, "errors": [], "failed_requests": [], "screenshots": []}

    def shot(page: Page, name: str, full: bool = False) -> None:
        """Save a screenshot (optionally full page) and record its name in the report."""
        page.screenshot(path=str(out / name), full_page=full)
        report["screenshots"].append(name)

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: report["errors"].append(str(e)))
        page.on(
            "response",
            lambda r: report["failed_requests"].append({"url": r.url, "status": r.status})
            if r.status >= 400 and not any(o in r.url for o in OPTIONAL)
            else None,
        )

        # 1. Insights: the question comes first and links to an exact moment.
        page.goto(f"{base}/#/findings")
        page.wait_for_selector(".card-feature", timeout=60000)
        assert page.locator("[data-card]").first.get_attribute("data-card") == "pose-vs-xy"
        assert not unnamed_controls(page), unnamed_controls(page)
        shot(page, "insights-1440.png", full=True)
        report["checks"].append("Insights opens on the research question with status, evidence and episode links")

        # 2. Task: find a meaningful episode and understand the comparison without documentation.
        started = time.perf_counter()
        page.locator('[data-card^="episode-"] a.btn-primary').first.click()
        page.wait_for_selector("#storyBody .play-read", timeout=60000)
        report["metrics"]["insight_to_episode_s"] = round(time.perf_counter() - started, 2)
        hash_ = page.evaluate("location.hash")
        assert hash_.startswith("#/studio/"), hash_
        frames = page.evaluate("""() => new Promise(resolve => { let n = 0; const t0 = performance.now();
          const tick = now => { n++; if (now - t0 < 2000) requestAnimationFrame(tick);
              else resolve(n / ((now - t0) / 1000)); };
          requestAnimationFrame(tick); })""")
        report["metrics"]["observe_playback_fps"] = round(frames, 1)
        assert page.locator("#studioPlay").get_attribute("data-playing") == "true", "Observe should play the episode"
        assert frames >= 25, f"playback below the 25 fps budget: {frames:.1f}"
        page.wait_for_timeout(2500)
        shot(page, "studio-observe-1440.png")
        for step in ("compare", "evidence"):
            page.locator("#nextStep").click()
            page.wait_for_function("s => document.querySelector('#studioCanvas').dataset.step === s", arg=step)
            page.wait_for_timeout(1700)  # let the camera, ring and morph transitions finish
            body = page.locator("#storyBody").inner_text()
            if step == "compare":
                assert "Tracking only" in body and ("With body orientation" in body)
                assert "not evidence that pose improves prediction" in body
            if step == "evidence":
                assert "case_rule_v1" in body and "reach_xy_v1" in body
            assert not unnamed_controls(page), (step, unnamed_controls(page))
            shot(page, f"studio-{step}-1440.png")
        report["checks"].append(
            "featured duel: What happened plays, each part renders its question, comparison and evidence"
        )

        # 3. Measured pose inspector and Research Lab hand-off at the same moment.
        page.locator("[data-action=pose]").click()
        page.wait_for_function(
            (
                "document.querySelector('#poseNote').textContent.includes('measured') || "
                "document.querySelector('#poseNote').textContent.includes('No measured')"
            )
        )
        page.wait_for_timeout(800)
        shot(page, "studio-pose-inspector-1440.png")
        page.keyboard.press("Escape")
        page.locator("#studioForward").click()
        playhead = page.locator("#studioTimeline").get_attribute("aria-valuenow")
        page.locator("#shareMoment").click()
        share = page.locator("#momentLink").input_value()
        assert share.endswith(f"/evidence?t={playhead}")
        page.keyboard.press("Escape")
        lab_href = page.locator("[data-lab-link=replay]").get_attribute("href")
        page.locator("[data-lab-link=replay]").click()
        page.wait_for_selector("#playerList .player-row.active", timeout=90000)
        player = int(lab_href.split("player=")[1].split("&")[0])
        clock = int(lab_href.split("clock=")[1].split("&")[0])
        page.wait_for_function(
            "c => Math.abs(Number(document.querySelector('#pitchCanvas').dataset.clock) - c) <= 100",
            arg=clock,
            timeout=60000,
        )
        assert page.locator(f"#playerList .player-row.active[data-player='{player}']").count() == 1
        page.wait_for_timeout(1500)
        shot(page, "lab-replay-from-studio-1440.png")
        assert share.endswith(page.locator("#labContext a").get_attribute("href"))
        page.locator("#labContext a").click()
        page.wait_for_selector("#tab-evidence[aria-selected=true]")
        assert page.locator("#studioTimeline").get_attribute("aria-valuenow") == playhead
        report["checks"].append(
            "Share and Lab links keep the selected moment; the Lab returns to the same Studio step and playhead"
        )

        # 4. Native match-data pages with the same episode of origin.
        return_hash = f"{hash_.rstrip('/')}/evidence?t={playhead}"
        page.locator("[data-lab-link=tracking]").click()
        page.wait_for_selector("#trackingDetails tbody tr", timeout=60000)
        assert page.locator("#dataPlayer").input_value() == str(player)
        assert page.locator("iframe").count() == 0
        assert page.locator("#labContext a").get_attribute("href") == return_hash
        shot(page, "tracking-data-1440.png")
        page.get_by_role("link", name="Events near this frame").click()
        page.locator("#dataNear").uncheck()
        page.locator("#dataPlayer").select_option("")
        page.wait_for_selector("#eventRows [data-event-index]", timeout=60000)
        page.locator("#eventDetails summary").click()
        assert page.locator("#eventDetails details[open]").is_visible()
        shot(page, "match-events-1440.png")
        page.get_by_role("link", name="Inspect tracking sample").click()
        page.wait_for_selector("#trackingDetails tbody tr", timeout=60000)
        assert page.locator("#labContext a").get_attribute("href") == return_hash
        report["checks"].append("native Tracking and Events browse the processed store and preserve the Studio origin")

        # 5. Tracking-only episode: honest missing-pose state.
        listing = page.evaluate("fetch('/api/matches/1996435/episodes').then(r => r.json())")
        xy = next(
            (
                e
                for e in listing.get("episodes", [])
                if e["pose"]["status"] == "unavailable" and e["outcome"]["lead_to_shot"]
            ),
            None,
        )
        if xy:
            started = time.perf_counter()
            page.evaluate("h => { location.hash = h; }", f"#/studio/1996435/{xy['episode_id']}/compare")
            page.wait_for_selector("#liveCompare .metric", timeout=60000)
            report["metrics"]["xy_episode_open_s"] = round(time.perf_counter() - started, 2)
            body = page.locator("#storyBody").inner_text()
            assert "No measured pose" in body and "not available" in body
            assert page.locator("#poseInspectButton").is_disabled()
            page.wait_for_timeout(1700)
            shot(page, "studio-xy-only-compare-1440.png")
            report["checks"].append("tracking-only episode explains what XY still shows; pose controls disabled")

        page.goto(f"{base}/#/lab/models")
        page.wait_for_selector("#labModels .data-table", timeout=60000)
        shot(page, "lab-models-1440.png", full=True)

        # 6. Responsive layouts and reduced motion.
        for width, height in ((768, 1024), (375, 812)):
            small = browser.new_page(viewport={"width": width, "height": height})
            small.emulate_media(reduced_motion="reduce")
            small.on("pageerror", lambda e: report["errors"].append(str(e)))
            small.goto(f"{base}/#/findings")
            small.wait_for_selector(".card-feature", timeout=60000)
            assert small.evaluate("document.documentElement.scrollWidth") <= width
            small.screenshot(path=str(out / f"insights-{width}.png"))
            report["screenshots"].append(f"insights-{width}.png")
            small.goto(f"{base}/{hash_}/compare")
            small.wait_for_selector("#liveCompare .metric", timeout=60000)
            assert small.locator("#studioPlay").get_attribute("data-playing") == "false"
            assert small.evaluate("document.documentElement.scrollWidth") <= width
            box = small.locator("#studioCanvas").bounding_box()
            assert box["height"] >= 250, box
            small.screenshot(path=str(out / f"studio-compare-{width}.png"), full_page=True)
            report["screenshots"].append(f"studio-compare-{width}.png")
            small.close()
            report["checks"].append(
                f"{width}px: no horizontal overflow, pitch >= 250 px tall, reduced motion does not autoplay"
            )

        timing = page.evaluate("""() => performance.getEntriesByType('resource')
            .filter(e => e.name.includes('/episodes/'))
            .map(e => ({url: e.name.split('/api/')[1], ms: Math.round(e.duration)}))""")
        report["metrics"]["episode_requests"] = timing
        browser.close()

    assert not report["errors"], report["errors"]
    assert not report["failed_requests"], report["failed_requests"]
    report["status"] = "passed"
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
