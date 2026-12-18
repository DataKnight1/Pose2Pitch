"""Verify measured team bodies against local DB-backed API data and failing context requests."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from playwright.sync_api import sync_playwright
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import lab_url


def main() -> None:
    """Check that the measured team bodies match the API source data and survive context-request failures."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    output = Path(__file__).resolve().parents[2] / "outputs" / "ui"
    output.mkdir(parents=True, exist_ok=True)
    report = {"checks": [], "errors": []}
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: report["errors"].append(str(error)))
        page.goto(lab_url(args.url))
        page.locator("#bootOverlay").wait_for(state="hidden", timeout=90000)
        # Posture must not depend on availability of selected-player analytics.
        page.route(
            "**/players/*/snapshot?*",
            lambda route: route.fulfill(
                status=503, content_type="application/json", body='{"detail":"Context temporarily unavailable (test)"}'
            ),
        )

        meta_by_match = {}

        def seek(timestamp: int, period: int = 1, match: int | None = None) -> None:
            """Seek by match time in a period: the slider is the playback clock (docs/architecture.md)."""
            meta = meta_by_match[match]
            offset = next(p["clock_offset_ms"] for p in meta["periods"] if p["period"] == period)
            page.locator("#timelineSlider").evaluate(
                """(el,t) => {
              el.value=t;el.dispatchEvent(new Event('input',{bubbles:true}));
              el.dispatchEvent(new Event('change',{bubbles:true}));
            }""",
                timestamp + offset,
            )
            page.wait_for_function(
                't => Number(document.querySelector("#pitchCanvas").dataset.timestamp)===t',
                arg=timestamp,
                timeout=90000,
            )

        matches = page.locator("#matchSelect option").evaluate_all("els=>els.map(el=>Number(el.value))")
        for match in matches:
            page.locator("#matchSelect").select_option(str(match))
            page.wait_for_function('!document.querySelector("#matchSelect").disabled', timeout=90000)
            meta = page.request.get(f"{args.url}/api/matches/{match}/meta").json()
            meta_by_match[match] = meta
            pose_status = meta["pose_source"]["status"]
            if meta["first_pose_timestamp_ms"] is None:
                report["checks"].append(
                    f"{match}: no measured pose in the store (status {pose_status}); body checks skipped"
                )
                continue
            first_aligned = math.ceil(meta["first_pose_timestamp_ms"] / 200) * 200
            first_period = meta["first_pose_period"]
            # The full archive covers the whole match; the official sample only ~12 s of one phase.
            moments = [(first_period, first_aligned), (first_period, first_aligned + 1000)]
            if pose_status == "full":
                # The first half's length differs by match, so the late moment is measured from its end.
                first_half = next(p for p in meta["periods"] if p["period"] == 1)
                late = (first_half["clock_end_ms"] - first_half["clock_offset_ms"]) // 1000 * 1000 - 22800
                moments += [(1, 1200), (1, 60200), (1, 120200), (1, late)]
            for period, timestamp in moments:
                seek(timestamp, period, match)
                source = page.request.get(
                    f"{args.url}/api/matches/{match}/segment?start_ms={timestamp}&duration_ms=1000&include_pose=true&period={period}"
                ).json()
                frame = next(f for f in source["frames"] if f["timestamp_ms"] == timestamp)
                tracked = {p["player_id"] for p in frame["players"]}
                observed = {
                    p["player_id"]
                    for p in source["pose_samples"]
                    if p["timestamp_ms"] == timestamp
                    and p["period"] == frame["period"]
                    and p["player_id"] in tracked
                    and p["skeleton"].get("neck")
                    and p["skeleton"].get("midHip")
                }
                actual = int(page.locator("#pitchCanvas").get_attribute("data-pose-count"))
                assert actual == len(observed), (match, timestamp, actual, len(observed))
                if observed:
                    player = next(p for p in meta["players"] if p["player_id"] in observed)
                    page.locator("#teamFilter").select_option(str(player["team_id"]))
                    page.locator(f'#playerList [data-player="{player["player_id"]}"]').click()
                    page.wait_for_function('document.querySelector("#poseCanvas").dataset.poseStatus==="available"')
                    assert int(page.locator("#pitchCanvas").get_attribute("data-pose-count")) == len(observed)
                    assert str(timestamp) in page.locator("#poseCanvas").get_attribute("data-sample-times")
                report["checks"].append(
                    f"{match} at {timestamp} ms: {actual} bodies match measured source; "
                    "context outage does not remove pose"
                )
            posed = moments[1]
            seek(posed[1], posed[0], match)
            # Cached return must be synchronous and not blank while context refreshes.
            seek(posed[1] + 6000 if pose_status != "full" else 60200, posed[0] if pose_status != "full" else 1, match)
            request_urls = []
            page.on("request", lambda request: request_urls.append(request.url) if "/segment?" in request.url else None)
            seek(posed[1], posed[0], match)
            assert not request_urls
            assert int(page.locator("#pitchCanvas").get_attribute("data-pose-count")) > 0
            seek(0, 1, match)
            assert int(page.locator("#pitchCanvas").get_attribute("data-pose-count")) == 0
            assert "No measured pose" in page.locator("#poseAge").inner_text()
            seek(posed[1], posed[0], match)
            report["checks"].append(f"{match}: cached seek restores bodies; genuine kickoff gap stays missing")
        posed_match = next(m for m in matches if meta_by_match.get(m, {}).get("first_pose_timestamp_ms") is not None)
        page.locator("#matchSelect").select_option(str(posed_match))
        page.wait_for_function('!document.querySelector("#matchSelect").disabled', timeout=90000)
        meta = meta_by_match[posed_match]
        seek(math.ceil(meta["first_pose_timestamp_ms"] / 200) * 200 + 1000, meta["first_pose_period"], posed_match)
        for width in [1440, 375]:
            page.set_viewport_size({"width": width, "height": 950})
            page.locator("#cameraPreset").select_option("follow")
            page.locator("#matchPanel").screenshot(path=str(output / f"team-pose-{width}.png"))
            assert int(page.locator("#pitchCanvas").get_attribute("data-pose-count")) > 0
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not report["errors"], report["errors"]
        browser.close()
    report["status"] = "passed"
    (output / "team-pose-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
