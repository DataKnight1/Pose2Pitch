"""Browser check for docs/architecture.md: the same match time in two periods must stay distinct.

Run against a running server built from real SkillCorner data:

    python scripts/checks/verify_period_clock.py --url http://127.0.0.1:8000 --match 1925299

Writes outputs/ui/period-clock-report.json and a screenshot. No Node/npm.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import lab_url

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    """Seek the same match time in both periods and check that the frames, labels and requests stay distinct."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--match", type=int, default=1925299)
    parser.add_argument("--time", default="46:00", help="a match time present in both halves")
    args = parser.parse_args()
    out = ROOT / "outputs" / "ui"
    out.mkdir(parents=True, exist_ok=True)
    errors, failed, requests, checks = [], [], [], []
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url) if "/api/" in r.url else None)
        page.on(
            "response",
            lambda r: failed.append({"url": r.url, "status": r.status})
            if r.status >= 400 and "/assets/" not in r.url and "favicon" not in r.url
            else None,
        )
        page.goto(lab_url(args.url))
        page.locator("#bootOverlay").wait_for(state="hidden", timeout=60000)
        page.wait_for_function("!document.querySelector('#matchSelect').disabled", timeout=60000)
        if page.locator("#matchSelect").input_value() != str(args.match):
            page.select_option("#matchSelect", str(args.match))
            page.wait_for_function("!document.querySelector('#matchSelect').disabled", timeout=60000)
        page.wait_for_function("document.querySelector('#frameInfo').textContent.startsWith('Frame')", timeout=60000)

        def seek(value: str, period: str) -> dict[str, object]:
            """Seek to a typed match time and return the clock, period and frame shown once it is reached."""
            page.fill("#seekTime", value)
            page.press("#seekTime", "Enter")
            page.wait_for_function(
                """([clock, period]) => document.querySelector('#matchClock').textContent === clock
                  && document.querySelector('#periodLabel').textContent === period
                  && document.querySelector('#frameInfo').textContent.startsWith('Frame')""",
                arg=[args.time, period],
                timeout=30000,
            )
            page.wait_for_timeout(400)
            info = page.locator("#frameInfo").inner_text()
            players = int(info.split("•")[1].split()[0]) if "•" in info else None
            return {
                "input": value,
                "clock": page.locator("#matchClock").inner_text(),
                "period": page.locator("#periodLabel").inner_text(),
                "frame_info": info,
                "players": players,
                "pitch_timestamp": page.locator("#pitchCanvas").get_attribute("data-timestamp"),
            }

        first = seek(args.time, "1st Half")
        second = seek(f"2H {args.time}", "2nd Half")
        assert first["period"] == "1st Half", first
        assert second["period"] == "2nd Half", second
        assert first["pitch_timestamp"] == second["pitch_timestamp"], (first, second)
        assert first["frame_info"] != second["frame_info"], "two halves rendered the same frame"
        assert all(s["players"] is None or s["players"] <= 22 for s in (first, second)), (first, second)
        checks.append("same match time resolves to distinct period-1 and period-2 frames")
        analytic = [u for u in requests if "/snapshot?" in u or "/context?" in u or "/timeline?" in u]
        assert analytic and all("period=" in u for u in analytic), analytic[-3:]
        checks.append("every snapshot/timeline/context request carries an explicit period")
        page.screenshot(path=str(out / "period-clock-2h.png"))
        browser.close()
    assert not errors, errors
    assert not failed, failed
    report = {
        "url": args.url,
        "match_id": args.match,
        "first_half": first,
        "second_half": second,
        "checks": checks,
        "errors": errors,
        "failed_requests": failed,
    }
    (out / "period-clock-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
