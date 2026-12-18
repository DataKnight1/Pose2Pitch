"""Verify the match page (docs/architecture.md) on every match of a live, processed store.

Run against a running server:
    python scripts/checks/verify_arena.py --url http://127.0.0.1:8000

For each match it flies in from the cover, compares the paused replay with the API sample,
uses every camera, engagement jump, pitch layer, period and analysis panel, checks the live
totals and the marked limbs against the API, and opens recorded gaps in ball and player
tracking. It checks every running example against its measured joints.
A phone pass uses reduced motion. Captures and the JSON report
are diagnostic output and stay outside the tracked source tree.

Frame times describe the renderer named in the report. Pass --gpu to use the graphics card
instead of the software renderer that automated checks use.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from dataclasses import asdict, dataclass, field
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Browser, Page, Response, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.body.metrics import pose_features
from pose2pitch.cli import ROOT

WAIT_MS: int = 60_000
SCAN_MS: int = 60_000
OPTIONAL: tuple[str, ...] = ("/assets/teams/", "/assets/common/no-photo.png", "favicon")
SOFTWARE_ARGS: list[str] = ["--enable-unsafe-swiftshader"]
GPU_ARGS: list[str] = ["--use-angle=d3d11", "--ignore-gpu-blocklist"]
FRAME_TIMES: str = """duration => new Promise(resolve => {
  const times = [];
  let last = performance.now();
  const start = last;
  const next = now => {
    times.push(now - last);
    last = now;
    if (now - start < duration) return requestAnimationFrame(next);
    times.sort((a, b) => a - b);
    const at = share => Number(times[Math.floor(share * (times.length - 1))].toFixed(1));
    resolve({median_ms: at(0.5), p95_ms: at(0.95), max_ms: at(1)});
  };
  requestAnimationFrame(next);
})"""
RENDERER: str = """() => {
  const gl = document.createElement('canvas').getContext('webgl2');
  const info = gl?.getExtension('WEBGL_debug_renderer_info');
  return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : 'unavailable';
}"""


@dataclass
class Report:
    """Evidence collected by one run."""

    url: str
    renderer: str = ""
    checks: list[str] = field(default_factory=list)
    metrics: dict[str, dict[str, float]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    failed_requests: list[str] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Gaps:
    """Playback clocks of recorded gaps, or None where the match has none."""

    ball_ms: int | None
    players_ms: int | None


def listen(page: Page, report: Report) -> None:
    """Collect browser exceptions and failed first-party requests.

    Args:
        page: Page to observe.
        report: Evidence that receives the failures.
    """

    def failed(response: Response) -> None:
        """Record an unexpected HTTP failure."""
        if response.status >= 400 and not any(part in response.url for part in OPTIONAL):
            report.failed_requests.append(f"{response.status} {response.url}")

    page.on("pageerror", lambda error: report.errors.append(str(error)))
    page.on("response", failed)


def capture(page: Page, out: Path, name: str, report: Report) -> None:
    """Save a viewport capture and record its name.

    Args:
        page: Page to capture.
        out: Output directory.
        name: File name.
        report: Evidence that receives the name.
    """
    page.screenshot(path=out / name)
    report.screenshots.append(name)


def sample(page: Page) -> int:
    """Return the playback clock of the source sample on screen once loading has finished."""
    page.wait_for_function(
        """() => {
          const stage = document.querySelector('#arenaStage');
          return stage.dataset.sample && stage.getAttribute('aria-busy') !== 'true';
        }""",
        timeout=WAIT_MS,
    )
    return int(page.locator("#arenaStage").get_attribute("data-sample") or -1)


def selection(page: Page) -> dict[str, str]:
    """Return the query parameters of the shareable address."""
    query: str = urlparse(page.url).fragment.partition("?")[2]
    return {key: values[0] for key, values in parse_qs(query).items()}


def find_gaps(page: Page, base: str, match_id: int, start_ms: int, end_ms: int) -> Gaps:
    """Find the first sample without a ball and the first without any player position.

    Args:
        page: Page whose request context reads the API.
        base: Server address.
        match_id: SkillCorner match identifier.
        start_ms: First playback clock to scan.
        end_ms: End of the scanned range.

    Returns:
        First clock of each kind of gap.
    """
    ball: int | None = None
    players: int | None = None
    for start in range(start_ms, end_ms, SCAN_MS):
        url: str = (
            f"{base}/api/matches/{match_id}/segment?start_ms={start}&duration_ms={SCAN_MS}"
            "&include_pose=false&timebase=playback"
        )
        for frame in page.request.get(url).json()["frames"]:
            located: bool = any(player["x"] is not None for player in frame["players"])
            if not located and players is None:
                players = frame["clock_ms"]
            if located and ball is None and (frame["ball"] is None or frame["ball"]["x"] is None):
                ball = frame["clock_ms"]
        if ball is not None and players is not None:
            break
    return Gaps(ball_ms=ball, players_ms=players)


def scrub(page: Page, clock_ms: int) -> int:
    """Move the timeline to a clock and return the sample that opens."""
    page.locator("#arenaSeek").evaluate(
        "(el, at) => { el.value = String(at); el.dispatchEvent(new Event('input', {bubbles: true})); }",
        clock_ms,
    )
    return sample(page)


def enter(page: Page, base: str, match_id: int, out: Path, report: Report, *, gpu: bool) -> None:
    """Fly in from the cover, play, and settle on a sample that equals the API record.

    Args:
        page: Desktop page.
        base: Server address.
        match_id: SkillCorner match identifier.
        out: Output directory.
        report: Evidence to extend.
        gpu: Whether the frame-time budget applies.
    """
    page.goto(f"{base}/#/insights")
    link = page.locator(f'.arena-match[href="#/arena?match={match_id}"]')
    link.wait_for(timeout=WAIT_MS)
    expect(page.locator("#arenaStage")).to_have_attribute("data-docked", "false")
    sample(page)
    capture(page, out, f"{match_id}-cover.png", report)
    started: float = time.perf_counter()
    link.click()
    first: int = sample(page)
    metrics: dict[str, float] = {"entry_s": round(time.perf_counter() - started, 2)}
    metrics.update(page.evaluate(FRAME_TIMES, 6000))
    report.metrics[str(match_id)] = metrics
    played: int = sample(page)
    assert played > first, "Playback did not advance"
    assert not gpu or metrics["median_ms"] <= 17, f"Below 60 frames a second: {metrics}"
    page.wait_for_function("document.documentElement.dataset.docked === 'true'")
    capture(page, out, f"{match_id}-landed.png", report)
    page.locator("#arenaPlay").click()
    expect(page.locator("#arenaAlignment")).to_have_text("Source tracking sample")
    clock: int = sample(page)
    chosen: dict[str, str] = selection(page)
    url: str = f"{base}/api/matches/{match_id}/segment?start_ms={clock}&duration_ms=1000&timebase=playback"
    record: dict = next(f for f in page.request.get(url).json()["frames"] if f["clock_ms"] == clock)
    assert chosen["match"] == str(match_id)
    assert (chosen["period"], chosen["t"]) == (str(record["period"]), str(record["timestamp_ms"]))
    assert int(chosen["player"]) in {player["player_id"] for player in record["players"]}
    tracked: int = sum(player["x"] is not None for player in record["players"])
    expect(page.locator("#arenaCoverage")).to_contain_text(f"of {tracked} players with 3D pose")
    report.checks.append(f"{match_id}: cover entry, playback, and a paused sample equal to the API record")


def analyse(page: Page, match_id: int, out: Path, report: Report) -> None:
    """Use every camera, engagement jump and analysis panel at one paused moment.

    Args:
        page: Desktop page with a paused match.
        match_id: SkillCorner match identifier.
        out: Output directory.
        report: Evidence to extend.
    """
    before: int = sample(page)
    page.locator("#arenaNext").click()
    # Next duel opens the duel in the Duels tab and replays it from 3 s before; pause it once it is open.
    page.wait_for_function("!document.querySelector('#panelDuel [data-open]').hidden", timeout=60000)
    page.wait_for_function("at => Number(document.querySelector('#arenaStage').dataset.sample) > at", arg=before)
    if page.locator("#arenaPlay").get_attribute("aria-label") == "Pause":
        page.locator("#arenaPlay").click()
    page.wait_for_timeout(300)
    duel: int = sample(page)
    for camera in ("player", "broadcast", "map", "chase"):
        page.locator(f'[data-camera="{camera}"]').click()
        expect(page.locator(f'[data-camera="{camera}"]')).to_have_attribute("aria-pressed", "true")
        assert sample(page) == duel, "A camera change moved the clock"
        capture(page, out, f"{match_id}-{camera}-paused.png", report)
    page.locator("#tabPlayer").click()
    panel = page.locator("#arenaAnalysis")
    for name in ("Twin", "Passes"):
        panel.get_by_text(name, exact=True).click()
        expect(panel).to_contain_text("Experimental", timeout=WAIT_MS)
        capture(page, out, f"{match_id}-{name.lower()}.png", report)
    panel.get_by_text("Body", exact=True).click()
    report.checks.append(f"{match_id}: engagement jump, four cameras, and body, Twin and pass panels at one sample")


def layers(page: Page, base: str, match_id: int, out: Path, report: Report) -> None:
    """Show every pitch layer, and check the marked limb and the live totals against the API.

    Args:
        page: Desktop page with a paused match.
        base: Server address.
        match_id: SkillCorner match identifier.
        out: Output directory.
        report: Evidence to extend.
    """
    canvas = page.locator("#arenaPitch")
    frames: set[str] = {canvas.evaluate("el => el.toDataURL()")}
    for surface in ("threat", "space"):
        page.locator(f'[name="surface"][value="{surface}"]').check()
        for relief in ("false", "true"):
            page.locator(f'[data-relief="{relief}"]').click()
            page.wait_for_timeout(1500)
            frames.add(canvas.evaluate("el => el.toDataURL()"))
            shape: str = "relief" if relief == "true" else "squares"
            capture(page, out, f"{match_id}-{surface}-{shape}.png", report)
        assert selection(page)["layer"] == surface, "The layer is missing from the address"
    assert len(frames) == 5, "Two pitch layers look the same"
    page.locator('[name="surface"][value="grass"]').check()

    root: str = f"{base}/api/matches/{match_id}"
    page.locator("#tabLoad").click()
    page.locator("[data-next-load]").click()
    sample(page)
    page.locator("#arenaPlay").click()
    sample(page)
    actions: list[dict] = page.request.get(f"{root}/body-load").json()["actions"]
    high: dict = next(a for a in actions if a["level"] == "high" and a["side"] and a["start_clock_ms"] >= 60_000)
    clock: int = scrub(page, (high["start_clock_ms"] + high["end_clock_ms"]) // 200 * 100)
    shown: str = page.locator("[data-now]").inner_text()
    active: list[dict] = [a for a in actions if a["start_clock_ms"] <= clock < a["end_clock_ms"] + 900]
    players: int = len({action["player_id"] for action in active})
    entries: int = page.locator("[data-now] li[data-level]").count()
    assert players > 0, "No action is active at its own time"
    assert entries == players, f"{entries} marked players instead of {players}: {shown}"
    page.locator('[data-camera="chase"]').click()
    capture(page, out, f"{match_id}-body-load.png", report)

    meta: dict = page.request.get(f"{root}/meta").json()
    scrub(page, meta["max_clock_ms"])
    page.locator("#tabMatch").click()
    ticks: list[list] = page.request.get(f"{root}/live").json()["ticks"]
    goals: list[int] = [sum(t[1] == "goal" and t[2] == side for t in ticks) for side in ("home", "away")]
    expect(page.locator("[data-score]")).to_have_text(f"{goals[0]} – {goals[1]}")
    page.locator('[data-camera="broadcast"]').click()
    report.checks.append(
        f"{match_id}: threat and space layers in both forms, {players} marked players and the final score "
        f"{goals[0]}-{goals[1]} equal to the API"
    )


def check_live_threat(page: Page, match_id: int, out: Path, report: Report) -> None:
    """Revisit 1H 23:14.9. Only these two examples are expected to peak in the ball's half."""
    clock = 1_394_900
    assert scrub(page, clock) == clock
    assert selection(page)["period"] == "1"
    page.locator('[name="surface"][value="threat"]').check()
    expect(page.locator("#surfaceLegend p")).to_contain_text("in possession", timeout=WAIT_MS)
    audit = page.evaluate(
        """async ([match, time]) => {
          const {api} = await import('/js/api.js');
          const {alignedControl, controlAt, surfaceCells} = await import('/js/pitch-layers.js');
          const {min_clock_ms: min} = await api.meta(match);
          const start = min + Math.floor((time - min) / 8000) * 8000;
          const ball = (await api.trackingWindow(match, time, 1000)).frames.find(f => f.clock_ms === time).ball;
          const grid = await api.pitchControl(match, start, 8000);
          const control = alignedControl(controlAt(grid.frames, time), ball);
          const surface = await api.threatSurface();
          const cells = surfaceCells('threat', {surface, control});
          const levels = cells.map(c => c?.level ?? 0);
          const peak = Math.max(...levels);
          const column = levels.indexOf(peak) % surface.columns;
          return {sign: control.attack_sign, column, peak, ball: ball.x,
            sameHalf: (column + .5 - surface.columns / 2) * ball.x > 0,
            supported: cells.every((cell, i) => !cell || control.reachable[i] && cell.level === cell.height)};
        }""",
        [match_id, clock],
    )
    assert audit["supported"] and audit["peak"] > 0 and audit["sameHalf"], audit
    capture(page, out, f"{match_id}-threat-23149.png", report)
    report.checks.append(f"{match_id}: 1H 23:14.9, reachable threat and matching relief {audit}")
    page.locator('[name="surface"][value="grass"]').check()


def navigate(page: Page, base: str, match_id: int, out: Path, report: Report) -> None:
    """Open every period and the recorded gaps, then leave.

    Args:
        page: Desktop page with a paused match.
        base: Server address.
        match_id: SkillCorner match identifier.
        out: Output directory.
        report: Evidence to extend.
    """
    meta: dict = page.request.get(f"{base}/api/matches/{match_id}/meta").json()
    for period in meta["periods"]:
        opened: int = scrub(page, period["clock_start_ms"])
        assert abs(opened - period["clock_start_ms"]) <= 200, f"Period {period['period']} opened at {opened}"
        expect(page.locator("#arenaPeriod")).to_have_value(str(period["period"]))
        expect(page.locator("#arenaClock")).to_have_text(re.compile(rf" {period['period']}H$"))
    last: int = scrub(page, meta["max_clock_ms"])
    assert last <= meta["max_clock_ms"]
    gaps: Gaps = find_gaps(page, base, match_id, meta["min_clock_ms"], meta["max_clock_ms"])
    found: list[str] = []
    if gaps.ball_ms is not None:
        assert scrub(page, gaps.ball_ms) == gaps.ball_ms
        expect(page.locator("#arenaBall")).to_have_text("Ball not tracked")
        capture(page, out, f"{match_id}-ball-gap.png", report)
        found.append(f"ball gap at {gaps.ball_ms} ms")
    if gaps.players_ms is not None:
        assert scrub(page, gaps.players_ms) == gaps.players_ms
        expect(page.locator("#arenaNotice")).to_contain_text("No tracking recorded at this moment")
        capture(page, out, f"{match_id}-tracking-gap.png", report)
        page.locator("#arenaNext").click()
        page.wait_for_function(
            "at => Number(document.querySelector('#arenaStage').dataset.sample) > at", arg=gaps.players_ms
        )
        expect(page.locator("#arenaCoverage")).to_contain_text("players with 3D pose")
        found.append(f"player gap at {gaps.players_ms} ms")
    page.locator('.p2p-nav a[data-route="twin"]').click()
    page.wait_for_selector("#matchReport[open] #twinView")
    frozen = sample(page)
    page.locator("#reportClose").click()
    page.wait_for_selector("#matchReport", state="hidden")
    assert sample(page) == frozen
    page.evaluate("location.hash = '#/studio'")
    page.wait_for_function("!document.querySelector('#arenaStage').dataset.sample")
    assert page.locator("#arenaPitch").get_attribute("data-match-renderer") is None, "The scene was not released"
    detail: str = ", ".join(found) or "no recorded gap"
    report.checks.append(f"{match_id}: {len(meta['periods'])} periods, {detail}, and release on leaving")


def phone(browser: Browser, base: str, match_id: int, out: Path, report: Report) -> None:
    """Open a match on a phone with reduced motion and check layout and controls.

    Args:
        browser: Running browser.
        base: Server address.
        match_id: SkillCorner match identifier.
        out: Output directory.
        report: Evidence to extend.
    """
    page: Page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    listen(page, report)
    page.goto(f"{base}/#/arena?match={match_id}")
    sample(page)
    expect(page.locator("#arenaPlay")).to_have_attribute("aria-label", "Play")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal page overflow"
    capture(page, out, f"{match_id}-phone.png", report)
    page.locator("#arenaStats").click()
    expect(page.locator("#panelMatch")).to_be_visible()
    capture(page, out, f"{match_id}-phone-analysis.png", report)
    page.locator("#arenaStats").click()
    dashboard(page, base, match_id, out, report)
    page.close()
    report.checks.append(f"{match_id}: 390 px layout, paused with reduced motion")


def dashboard(page: Page, base: str, match_id: int, out: Path, report: Report) -> None:
    """Check that the report opens a measured example and that analysis follows its sample."""
    page.locator("#menuToggle").click()
    page.locator('#mobileMenu [data-route="demand"]').click()
    expect(page.locator(".compare-line")).to_have_count(6, timeout=WAIT_MS)
    page.locator('[data-sort="sprint_distance_m"]').click()
    first = page.locator("[data-athlete]").first
    player_id = int(first.get_attribute("data-athlete") or -1)
    first.click()
    target = page.locator('[data-run="sprint"]')
    target.wait_for(timeout=WAIT_MS)
    target.scroll_into_view_if_needed()
    capture(page, out, f"{match_id}-running-profile.png", report)
    path = f"{base}/api/matches/{match_id}/players/{player_id}/running-posture"
    band = page.request.get(path).json()["bands"]["sprint"]
    example = band["example"]
    assert band["steps"] >= band["usable"] >= band["count"] > 0
    assert example["skeleton"] and abs(example["pose_timestamp_ms"] - example["timestamp_ms"]) <= 20
    target.click()
    at = sample(page)
    params = selection(page)
    assert int(params["player"]) == player_id and int(params["period"]) == example["period"]
    assert int(params["t"]) == example["timestamp_ms"]
    page.locator('[data-hud-mode="orientation"]').click()
    expect(page.locator(".hud-results")).to_contain_text("Experimental DRS", timeout=WAIT_MS)
    page.locator("#arenaModels").click()
    expect(page.locator("[data-study-match] option:checked")).to_have_attribute(
        "data-match-id", str(match_id), timeout=WAIT_MS
    )
    page.locator('[data-study-page="models"]').click()
    expect(page.locator("#lab-cards")).to_be_visible()
    page.locator("#reportClose").click()
    assert sample(page) == at
    page.locator("#menuToggle").click()
    page.locator('#mobileMenu [data-route="source"]').click()
    expect(page.locator("#matchReport #trackingPage")).to_be_visible(timeout=WAIT_MS)
    assert int(selection(page)["clock"]) == at
    page.keyboard.press("Escape")
    expect(page.locator("#matchReport")).to_be_hidden()
    assert sample(page) == at
    report.checks.append(f"{match_id}: measured sprint, orientation, evidence fold and tracking at one clock")


def running_examples(page: Page, base: str, match_id: int, report: Report) -> None:
    """Recompute angles from each returned skeleton using the store's two-decimal precision."""
    url = f"{base}/api/matches/{match_id}"
    players = page.request.get(f"{url}/meta").json()["players"]
    checked = 0
    for player in players:
        player_id = player["player_id"]
        response = page.request.get(f"{url}/players/{player_id}/running-posture").json()
        assert response["match_id"] == match_id and response["player_id"] == player_id
        for key in ("hsr", "sprint"):
            band = response["bands"][key]
            assert band["steps"] >= band["usable"] >= band["count"] >= 0
            example = band["example"]
            if not band["usable"]:
                assert example is None
                continue
            assert band["count"] and example["skeleton"] and example["pose_confidence"] >= 50
            assert abs(example["pose_timestamp_ms"] - example["timestamp_ms"]) <= 20
            angles = pose_features(example["skeleton"])
            lean = round(angles["trunk_lean_deg"], 2)
            bend = 180 - (round(angles["left_knee_deg"], 2) + round(angles["right_knee_deg"], 2)) / 2
            for name, angle in (("lean_bin_deg", lean), ("bend_bin_deg", bend)):
                assert example[name] <= angle < example[name] + 10, (match_id, player_id, key, name, angle)
            checked += 1
    report.checks.append(f"{match_id}: {len(players)} player profiles, {checked} measured examples within both bins")


def main(argv: list[str] | None = None) -> int:
    """Run the live checks and write the report.

    Args:
        argv: Command-line arguments. Defaults to the process arguments.

    Returns:
        Zero when every check passed.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "cache" / "arena-verification")
    parser.add_argument("--gpu", action="store_true", help="render on the graphics card and enforce 60 frames a second")
    args: argparse.Namespace = parser.parse_args(args=argv)
    base: str = args.url.rstrip("/")
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    report: Report = Report(url=base)
    try:
        with sync_playwright() as runtime:
            browser: Browser = runtime.chromium.launch(
                channel="chromium" if args.gpu else None, args=GPU_ARGS if args.gpu else SOFTWARE_ARGS
            )
            page: Page = browser.new_page(viewport={"width": 1440, "height": 900})
            listen(page, report)
            report.renderer = page.evaluate(RENDERER)
            matches: list[dict] = page.request.get(f"{base}/api/matches").json()
            assert matches, "The store has no processed match"
            for match in matches:
                match_id: int = match["match_id"]
                enter(page, base, match_id, out, report, gpu=args.gpu)
                analyse(page, match_id, out, report)
                layers(page, base, match_id, out, report)
                check_live_threat(page, match_id, out, report)
                navigate(page, base, match_id, out, report)
                phone(browser, base, match_id, out, report)
                running_examples(page, base, match_id, report)
                print(f"Match {match_id} passed.", flush=True)
            browser.close()
        assert not report.errors, report.errors
        assert not report.failed_requests, report.failed_requests
        return 0
    except Exception as error:
        report.errors.append(str(error))
        raise
    finally:
        path: Path = out / "report.json"
        path.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")
        print(f"Match page report: {path} ({len(report.checks)} checks)")


if __name__ == "__main__":
    raise SystemExit(main())
