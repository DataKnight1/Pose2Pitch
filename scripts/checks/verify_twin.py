"""Verify the Defensive Twin experience against a live, processed match store."""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
WAIT_MS = 60_000
TIME = re.compile(r"\d+:\d{2}\.\d · P[12]")


def _selection(page: Page) -> dict[str, str]:
    """Read the semantic selection from the shareable hash."""
    fragment = urlparse(page.url).fragment
    query = fragment.partition("?")[2]
    return {key: values[0] for key, values in parse_qs(query).items()}


def _settled(page: Page) -> None:
    """Wait for a usable match snapshot and its completed render."""
    expect(page.locator("#twinStatus")).to_have_text(re.compile(r"SkillCorner"), timeout=WAIT_MS)
    expect(page.locator("#twinView")).not_to_have_attribute("aria-busy", "true", timeout=WAIT_MS)


def _shot(page: Page, directory: Path, name: str, report: dict, *, full_page: bool = False) -> None:
    """Capture a stable viewport and add its filename to the evidence report."""
    if full_page:
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
    page.screenshot(path=str(directory / name), animations="disabled", full_page=full_page)
    report["screenshots"].append(name)


def _listen(page: Page, report: dict) -> None:
    """Collect browser exceptions and failed first-party requests."""
    page.on("pageerror", lambda error: report["errors"].append(str(error)))
    page.on(
        "response",
        lambda response: report["failed_requests"].append({"url": response.url, "status": response.status})
        if response.status >= 400 and "/assets/teams/" not in response.url and "favicon" not in response.url
        else None,
    )


def _desktop(page: Page, base: str, out: Path, report: dict) -> str:
    """Exercise the complete desktop journey and return the selected episode hash."""
    page.goto(f"{base}/#/findings")
    finding = page.locator(".finding-lead").filter(has_text="Adding posture")
    expect(finding).to_contain_text("one-second displacement", timeout=WAIT_MS)
    expect(page.get_by_role("link", name="Compare the models")).to_have_attribute("href", "#/lab/models")
    finding.scroll_into_view_if_needed()
    _shot(page, out, "discover-primary-result.png", report)
    report["checks"].append("The findings present the primary recorded result and links to the Research Lab")

    started = time.perf_counter()
    page.goto(f"{base}/#/twin")
    _settled(page)
    report["metrics"]["initial_workspace_s"] = round(time.perf_counter() - started, 2)
    initial = _selection(page)
    assert {"match", "period", "t", "player", "horizon"} <= initial.keys(), initial
    expect(page.locator("#twinClock")).to_have_text(TIME)
    expect(page.locator("#twinInspector")).to_contain_text("Pose minus tracking arrival")
    expect(page.locator("#twinStudioLink")).to_have_attribute("href", re.compile(r"^#/studio/.+\?t="))
    _shot(page, out, "twin-arrival-desktop.png", report, full_page=True)

    page.locator("#twinLayer").select_option("tracking")
    expect(page.locator("#twinLegend")).to_contain_text("Tracking arrival")
    pitch = page.locator("#twinPitch")
    pitch.focus()
    pitch.press("ArrowRight")
    expect(page.locator("#twinCell")).to_contain_text("Tracking arrival")
    pitch.press("ArrowRight")
    expect(page.locator("#twinCell")).to_have_text(re.compile(r"m · Tracking arrival"))
    page.locator("#twinScope").click()
    expect(page.locator("#twinScope")).to_have_attribute("aria-pressed", "true")
    page.locator("#twinHorizon").select_option("500")
    _settled(page)
    assert _selection(page)["horizon"] == "500"
    page.locator("#twinForward").click()
    _settled(page)
    moved = _selection(page)
    assert int(moved["t"]) == int(initial["t"]) + 100 and moved["period"] == initial["period"], moved
    report["checks"].append("Desktop Deep Link, keyboard pitch inspection, team overlay, horizon and exact frame step")
    clock = page.locator("#twinClock")
    before_play = clock.inner_text()
    play = page.locator("#twinPlay")
    play.click()
    expect(play).to_have_attribute("aria-pressed", "true")
    expect(clock).not_to_have_text(before_play, timeout=WAIT_MS)
    play.click()
    expect(play).to_have_attribute("aria-pressed", "false")
    _settled(page)
    paused = clock.inner_text()
    page.wait_for_timeout(350)
    expect(clock).to_have_text(paused)
    report["checks"].append("Snapshot playback advances and the playhead holds after pause")

    page.get_by_role("button", name="Visual access", exact=True).click()
    expect(page.locator("#twinInspector")).to_contain_text("Estimated visual access")
    page.locator("#twinLayer").select_option("occlusion")
    expect(page.locator("#twinLegend")).to_contain_text("Estimated occlusion")
    _shot(page, out, "twin-vision-desktop.png", report)
    page.get_by_role("button", name="Defensive unit", exact=True).click()
    expect(page.locator("#twinInspector")).to_contain_text("Nearest defensive support")
    region = page.locator("#twinRegion")
    counts = page.locator("#twinInspector").get_by_text("Pose-supported region cells").locator("..").locator("dd")
    half_counts = counts.inner_text()
    region.select_option("centre")
    expect(counts).not_to_have_text(half_counts)
    report["checks"].append("Visual access and selectable defensive-unit regions use the synchronized snapshot")

    page.locator("#twinBrowse").click()
    expect(page.locator("#twinEpisodesDialog")).to_be_visible()
    expect(page.locator("#twinEpisodeList button").first).to_be_visible(timeout=WAIT_MS)
    page.locator("#twinEpisodeType").select_option("off_ball_run")
    expect(page.locator("#twinEpisodeCount")).to_have_text(re.compile(r"\d+ episodes"))
    assert page.locator("#twinEpisodeList button").count() > 0
    page.locator("#twinEpisodeType").select_option("defensive_phase")
    expect(page.locator("#twinEpisodeList button").first).to_contain_text("Defensive unit", timeout=WAIT_MS)
    page.locator("#twinEpisodeType").select_option("on_ball_engagement")
    expect(page.locator("#twinEpisodeList button").first).to_be_visible(timeout=WAIT_MS)
    page.locator("#twinEpisodeList button").first.click()
    _settled(page)
    expect(page.locator("#twinEpisodesDialog")).to_be_hidden()
    article = _selection(page)
    assert article.get("from"), article
    page.get_by_role("button", name="Anatomy", exact=True).click()
    expect(page.locator("#twinStatus")).to_contain_text("readiness available", timeout=WAIT_MS)
    expect(page.locator("#twinPoseCaption")).to_contain_text("Measured pose at", timeout=WAIT_MS)
    article = _selection(page)
    expect(page.locator("#twinInspector")).to_contain_text("Defensive Readiness Index")
    page.locator("#twinJointSelect").select_option("j:midHip")
    expect(page.locator("#twinJointReadout")).to_have_text(re.compile(r"p90 \d+\.\d cm"))
    _shot(page, out, "twin-anatomy-desktop.png", report, full_page=True)

    page.locator('[data-twin-mode="data"]').click()
    _settled(page)
    expected_keys = ("match", "period", "t", "player")
    assert all(_selection(page)[key] == article[key] for key in expected_keys)
    expect(page.locator("#twinTitle")).to_have_text("Data Explorer")
    expect(page.locator("#twinInspector")).to_contain_text("Measured joints and source uncertainty")
    expect(page.locator("#twinRawTracking")).to_have_attribute("href", re.compile(r"^#/lab/tracking\?match="))
    expect(page.locator("#twinRawEvents")).to_have_attribute("href", re.compile(r"^#/lab/events\?match="))
    page.get_by_text("Model outputs and versions", exact=True).click()
    expect(page.get_by_text("Spatial model version", exact=True)).to_be_visible()
    _shot(page, out, "data-explorer-desktop.png", report, full_page=True)
    align = _selection(page)
    page.locator("#twinRawTracking").click()
    back = page.get_by_role("link", name="Back to the selected moment", exact=True)
    expect(back).to_have_attribute("href", re.compile(r"^#/data\?match="), timeout=WAIT_MS)
    back.click()
    _settled(page)
    assert all(_selection(page)[key] == align[key] for key in (*expected_keys, "horizon")), _selection(page)
    report["checks"].append("Episode browse, anatomical highlight and data provenance preserve one match selection")

    page.locator('#researchTabs a[data-tab="lab/models"]').click()
    expect(page.locator(".twin-research")).to_contain_text("Exploratory", timeout=WAIT_MS)
    expect(page.locator("[data-study-body]")).to_contain_text("Posture")
    page.locator("[data-study-horizon]").select_option("500")
    expect(page.locator("[data-study-body]")).to_contain_text("Posture")
    _shot(page, out, "defensive-twin-evidence-desktop.png", report)
    report["checks"].append("Models and evidence presents the real-data ablation and horizon filter")
    return urlencode({key: article[key] for key in expected_keys})


def _mobile(page: Page, base: str, query: str, out: Path, report: dict) -> None:
    """Verify phone layout and measured anatomy without WebGL."""
    page.add_init_script("""(() => {
      const getContext = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function(type, ...args) {
        if (type.includes('webgl')) return null;
        return getContext.call(this, type, ...args);
      };
    })();""")
    page.goto(f"{base}/#/twin?{query}")
    _settled(page)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal page overflow"
    assert page.evaluate("document.createElement('canvas').getContext('webgl2') === null")
    expect(page.locator("#twinClock")).to_have_text(TIME)
    _shot(page, out, "twin-arrival-phone.png", report, full_page=True)
    page.get_by_role("button", name="Anatomy", exact=True).click()
    expect(page.locator("#twinPoseCaption")).to_contain_text("Measured pose at", timeout=WAIT_MS)
    pose = page.locator("#twinSkeleton")
    expect(pose).to_have_attribute("data-pose-renderer", "projection")
    expect(pose).to_have_attribute("aria-label", re.compile(r"Projected measured skeleton"))
    page.locator("#twinJointSelect").select_option("j:midHip")
    expect(page.locator("#twinJointReadout")).to_have_text(re.compile(r"p90 \d+\.\d cm"))
    assert pose.evaluate("""canvas => {
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      return pixels.some((channel, index) => index % 4 === 3 && channel !== 0);
    }"""), "Empty fallback canvas"
    assert page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
    _shot(page, out, "twin-anatomy-phone-no-webgl.png", report, full_page=True)
    report["checks"].append(
        "375 px mobile layout and measured 2D anatomy fallback with reduced motion and disabled WebGL"
    )


def main(argv: list[str] | None = None) -> int:
    """Run live browser checks and write diagnostic captures outside the tracked source tree."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "cache" / "twin-verification")
    args = parser.parse_args(argv)
    base = args.url.rstrip("/")
    args.out.mkdir(parents=True, exist_ok=True)
    report = {"url": base, "checks": [], "metrics": {}, "errors": [], "failed_requests": [], "screenshots": []}
    try:
        with sync_playwright() as runtime:
            chromium = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
            page = chromium.new_page(viewport={"width": 1440, "height": 1000})
            _listen(page, report)
            query = _desktop(page, base, args.out, report)
            print("Defensive Twin desktop and Research Lab checks passed.", flush=True)
            page = chromium.new_page(viewport={"width": 375, "height": 812}, reduced_motion="reduce")
            _listen(page, report)
            _mobile(page, base, query, args.out, report)
            chromium.close()
        assert not report["errors"], report["errors"]
        assert not report["failed_requests"], report["failed_requests"]
        return 0
    except Exception as error:
        report["errors"].append(str(error))
        raise
    finally:
        path = args.out / "report.json"
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Defensive Twin browser report: {path} ({len(report['checks'])} checks)")


if __name__ == "__main__":
    raise SystemExit(main())
