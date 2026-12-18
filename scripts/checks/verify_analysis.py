"""Browser check of the Analysis tab against a running real-data server.

    python scripts/checks/verify_analysis.py --url http://127.0.0.1:8000
Writes outputs/ui/analysis-report.json and screenshots. No Node/npm.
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
    """Drive the Analysis tab at a stored pose moment, check every layer and save the report and screenshots."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--match", type=int, default=1925299)
    parser.add_argument("--time", default="2H 77:36", help="a moment inside the stored pose (official sample phase)")
    args = parser.parse_args()
    out = ROOT / "outputs" / "ui"
    out.mkdir(parents=True, exist_ok=True)
    errors, failed, report = [], [], {"url": args.url, "layers": {}}
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "response",
            lambda r: failed.append({"url": r.url, "status": r.status})
            if r.status >= 400 and "/assets/" not in r.url and "favicon" not in r.url
            else None,
        )
        page.goto(lab_url(args.url))
        page.locator("#bootOverlay").wait_for(state="hidden", timeout=60000)
        page.wait_for_function("!document.querySelector('#matchSelect').disabled", timeout=60000)
        page.fill("#seekTime", args.time)
        page.press("#seekTime", "Enter")
        page.wait_for_timeout(1500)
        # choose a player with a measured body at this moment, via the public API
        meta = page.request.get(f"{args.url}/api/matches/{args.match}/meta").json()
        seek_ms = int(page.locator("#pitchCanvas").get_attribute("data-timestamp"))
        segment = page.request.get(
            f"{args.url}/api/matches/{args.match}/segment?start_ms={seek_ms}&duration_ms=1000"
            f"&period=2&include_pose=true"
        ).json()
        with_pose = sorted({s["player_id"] for s in segment["pose_samples"] if s["skeleton"]})
        player = next(p for p in meta["players"] if p["player_id"] in with_pose)
        page.select_option("#teamFilter", str(player["team_id"]))
        page.click(f"#playerList [data-player='{player['player_id']}']")
        page.wait_for_timeout(800)
        report["player_id"] = player["player_id"]
        page.click("#analysisTab")
        for layer in ("reach", "space", "vision", "options"):
            page.click(f"[data-analysis-layer='{layer}']")
            page.wait_for_function(
                "([l]) => document.querySelector('#analysisCanvas').dataset.layer === l "
                "&& document.querySelector('#analysisCanvas').dataset.status !== undefined",
                arg=[layer],
                timeout=30000,
            )
            page.wait_for_timeout(600)
            report["layers"][layer] = {
                "status": page.locator("#analysisCanvas").get_attribute("data-status"),
                "note": page.locator("#analysisNote").inner_text(),
                "details": page.locator("#analysisDetails li").all_inner_texts(),
            }
            page.locator("#analysisPane").screenshot(path=str(out / f"analysis-{layer}.png"))
        browser.close()
    report["errors"], report["failed_requests"] = errors, failed
    (out / "analysis-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    assert not errors and not failed, (errors, failed)
    assert all(layer["note"] for layer in report["layers"].values())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
