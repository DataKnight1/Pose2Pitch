"""Exercise native readers against the configured local matches, with no uploads."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import Frame, sync_playwright
from common import LEGACY_VIEWS, lab_url, open_legacy_view  # noqa: F401


def main() -> None:
    """Load both matches in the native readers, exercise playback, plots, reload and mobile layouts."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    output = Path(__file__).resolve().parents[1] / "artifacts" / "ui"
    output.mkdir(parents=True, exist_ok=True)
    report = {"checks": [], "errors": [], "external_requests": []}
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: report["errors"].append(str(error)))
        page.on(
            "request",
            lambda request: report["external_requests"].append(request.url)
            if request.url.startswith("http") and not request.url.startswith(args.url)
            else None,
        )
        page.goto(lab_url(args.url))
        page.locator("#bootOverlay").wait_for(state="hidden", timeout=60000)
        ids = page.locator("#matchSelect option").evaluate_all("(els) => els.map(el => el.value)")
        open_legacy_view(page, "readers")

        def ready(kind: str, match: str) -> Frame:
            """Wait until the `kind` reader has loaded `match` and return its iframe."""
            page.wait_for_function(
                """({kind,match}) => {
                const status=document.querySelector('#readerStatus');
                const frame=document.querySelector(`#${kind}ReaderFrame`);
                return status.dataset.state==='error' ||
                  (status.dataset.state==='ready' && frame.dataset.loadedMatch===match);
            }""",
                arg={"kind": kind, "match": match},
                timeout=180000,
            )
            assert page.locator("#readerStatus").get_attribute("data-state") == "ready", page.locator(
                "#readerStatus"
            ).inner_text()
            return page.locator(f"#{kind}ReaderFrame").element_handle().content_frame()

        for match in ids:
            # select_option fires `change` even for the selected value, which reloads that match while
            # ready() can still see the previous load as ready; a browser select never does that.
            if page.locator("#matchSelect").input_value() != match:
                page.locator("#matchSelect").select_option(match)
            page.locator("[data-reader=tracking]").click()
            tracking = ready("tracking", match)
            count = tracking.evaluate("__viewer.state.validIdx.length")
            assert count > 50000, (match, count, page.locator("#readerStatus").inner_text())
            assert tracking.locator("canvas").count() > 0
            position = tracking.evaluate("__viewer.state.pos")
            tracking.locator("#playBtn").click()
            tracking.wait_for_function("pos => __viewer.state.pos > pos", arg=position)
            tracking.locator("#playBtn").click()
            report["checks"].append(f"{match}: {count} valid tracking frames; native playback advances")
            page.locator("[data-reader=events]").click()
            events = ready("events", match)
            events.wait_for_function('document.body.innerText.includes("ROWS")', timeout=30000)
            assert match in events.locator("body").inner_text()
            assert events.evaluate('document.querySelectorAll("svg path,svg line").length') > 20
            for label in ["Summary Tables", "Head.*Head", "Pitch Plots"]:
                events.get_by_text(re.compile(f"^{label}$", re.I)).first.click()
            report["checks"].append(f"{match}: native events plots and analysis tabs work")
            page.screenshot(path=str(output / f"readers-{match}.png"), full_page=True)

        page.locator("#readerReload").click()
        events = ready("events", ids[-1])
        report["checks"].append("reload retains the correct selected match")
        page.set_viewport_size({"width": 375, "height": 812})
        page.wait_for_timeout(500)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        plot = events.locator(".dt-events-plot svg").first
        assert plot.bounding_box()["width"] > 300, "Mobile event pitch must not collapse between sidebars"
        assert plot.bounding_box()["height"] > 250
        for label in ["Summary Tables", "Head.*Head", "Pitch Plots"]:
            events.get_by_text(re.compile(f"^{label}$", re.I)).first.click()
        report["checks"].append("mobile event pitch remains visible; analysis tabs remain reachable")
        page.screenshot(path=str(output / "readers-mobile.png"), full_page=True)
        page.locator("[data-reader=tracking]").click()
        tracking = ready("tracking", ids[-1])
        page.wait_for_timeout(500)
        box = tracking.locator("#pitchCanvas").bounding_box()
        assert box["width"] > 300 and box["height"] > 180, "Mobile tracking pitch must stay visible"
        assert tracking.locator("#playBtn").is_visible()
        assert tracking.locator("#scrubber").is_visible()
        page.screenshot(path=str(output / "tracking-mobile.png"), full_page=True)
        report["checks"].append("mobile tracking pitch and transport remain visible")
        assert not report["errors"], report["errors"]
        assert not report["external_requests"], report["external_requests"]
        browser.close()
    report["status"] = "passed"
    (output / "readers-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
