"""Scroll flight, pitch layers, body-load signal and live data of the match page (docs/architecture.md) in Chromium."""

import pytest

from test_arena_browser import SEGMENT, arena_payloads, linked, sample  # noqa: F401
from test_episodes import M, store  # noqa: F401
from test_pose_viewer import browser, static_url  # noqa: F401
from test_ux_browser import api_payloads, open_app  # noqa: F401

COLUMNS, ROWS = 21, 14
MODULE_PAGE = "**/match-page-modules"


@pytest.fixture
def modules(browser, static_url):  # noqa: F811
    """Blank page on the app's origin for testing pure module functions."""
    page = browser.new_page()
    page.route(MODULE_PAGE, lambda route: route.fulfill(body="<p></p>", content_type="text/html"))
    page.goto(static_url + "/match-page-modules")
    yield page
    page.close()


@pytest.fixture
def layer_payloads(arena_payloads):  # noqa: F811
    """Add a threat surface, one possession window, one flagged action and a small ledger to the fixture."""
    frames = arena_payloads[SEGMENT]["frames"]
    player = frames[0]["players"][0]["player_id"]
    cells = COLUMNS * ROWS
    start, end = frames[0]["clock_ms"], frames[-1]["clock_ms"]
    arena_payloads["/api/threat-surface"] = {
        "metric_version": "threat_surface_v1",
        "columns": COLUMNS,
        "rows": ROWS,
        "cells": [index % COLUMNS / 200 for index in range(cells)],
        "maximum": (COLUMNS - 1) / 200,
    }
    arena_payloads[f"/api/matches/{M}/pitch-control"] = {
        "frames": [
            {"clock_ms": clock, "attacking_side": "away", "attack_sign": 1, "control": [80] * cells}
            for clock in range(start, end + 400, 400)
        ]
    }
    arena_payloads[f"/api/matches/{M}/body-load"] = {
        "metric_version": "body_load_v1",
        "policy": {
            "moving_mps": 3,
            "braking_mps2": 4,
            "hard_braking_mps2": 6,
            "shallow_knee_deg": 30,
            "sprint_mps": 7,
        },
        "limitations": ["It does not predict injuries."],
        "actions": [
            {
                "player_id": player,
                "kind": "hard_braking",
                "level": "high",
                "side": "right",
                "limbs": ["rThigh", "rShank"],
                "start_clock_ms": start,
                "end_clock_ms": end,
                "peak_value": 6.4,
                "speed_mps": 5.0,
                "knee_flexion_deg": 24.0,
                "shallow_knee": True,
            }
        ],
    }
    arena_payloads[f"/api/matches/{M}/live"] = {
        "metric_version": "live_match_v1",
        "ticks": [[start, "pass", "home", player, 1.0], [start, "threat", "home", player, 0.05]],
        "distance_m": {"clock_ms": [start], "home": [1500.0], "away": [1200.0]},
        "possession_s": {"clock_ms": [start], "home": [30.0], "away": [10.0]},
    }
    return arena_payloads


def test_live_totals_never_count_the_future(modules):
    """The ledger folds up to the playhead only, and an unknown accuracy stays unknown."""
    result = modules.evaluate("""async () => {
      const {foldLedger, seriesAt, threatByMinute} = await import('/js/live-stats.js');
      const series = {clock_ms: [1000, 2000], home: [5, 9], away: [1, 2]};
      const ledger = {ticks: [[1000, 'pass', 'home', 1, 1], [1000, 'threat', 'home', 1, .04],
        [2000, 'pass', 'home', 1, 0], [2000, 'shot', 'away', 2, 1], [2000, 'goal', 'away', 2, 1],
        [61000, 'threat', 'away', 2, .2]], distance_m: series, possession_s: series};
      const early = foldLedger(ledger, 1500), late = foldLedger(ledger, 2000);
      return {early, late, before: seriesAt(series, 'home', 999), at: seriesAt(series, 'home', 2000),
        bins: threatByMinute(ledger, 60500).slice(0, 2), later: threatByMinute(ledger, 61000).slice(0, 2)};
    }""")
    assert result["early"]["home"]["accuracy"] == 1 and result["early"]["away"]["goals"] == 0
    assert result["early"]["away"]["accuracy"] is None
    assert result["late"]["home"]["accuracy"] == 0.5 and result["late"]["away"]["goals"] == 1
    assert (result["before"], result["at"]) == (0, 9)
    assert [bin_["away"] for bin_ in result["bins"]] == [0, 0]
    assert [bin_["away"] for bin_ in result["later"]] == [0, 0.2]


def test_load_signal_follows_the_action_and_prefers_the_higher_level(modules):
    """A limb is marked from the start of its action until the display hold ends, never before."""
    result = modules.evaluate("""async () => {
      const {activeLoads, loadLabel, loadRanking, loadReason, HOLD_MS} = await import('/js/body-load.js');
      const base = {player_id: 7, side: null, limbs: [], peak_value: 5, speed_mps: 5, knee_flexion_deg: null};
      const actions = [{...base, kind: 'sharp_cut', level: 'elevated', start_clock_ms: 1000, end_clock_ms: 1400},
        {...base, kind: 'hard_braking', level: 'high', side: 'left', start_clock_ms: 1200, end_clock_ms: 1500}];
      const level = clock => activeLoads(actions, clock).get(7)?.level ?? null;
      return {levels: [999, 1000, 1200, 1500 + HOLD_MS - 1, 1500 + HOLD_MS].map(level),
        unknown: loadLabel(actions[0]), known: loadLabel(actions[1]), reason: loadReason(actions[1]),
        ranking: loadRanking(actions, 1100)};
    }""")
    assert result["levels"] == [None, "elevated", "high", "high", None]
    assert result["unknown"] == "Sharp cut"  # an unknown side is never named
    assert result["known"] == "Hard braking, left leg"
    assert result["reason"] == "5.0 m/s² at 18 km/h"
    assert result["ranking"] == [{"player_id": 7, "high": 0, "total": 1}]


def test_surface_turns_with_the_attack_and_keeps_missing_cells_empty(modules):
    """Threat follows the attack direction, gaps stay empty, and control is blended only inside one possession."""
    result = modules.evaluate("""async () => {
      const {controlAt, surfaceCells, alignedControl} = await import('/js/pitch-layers.js');
      const surface = {cells: [0, null, .04], maximum: .04};
      const control = sign => ({attack_sign: sign, attacking_side: 'home', control: [100, 100, 25]});
      const level = cells => cells.map(cell => cell && cell.level);
      const at = (clock, side, value) => ({clock_ms: clock, attacking_side: side, attack_sign: 1, control: [value]});
      return {right: level(surfaceCells('threat', {surface, control: control(1)})),
        left: level(surfaceCells('threat', {surface, control: control(-1)})),
        height: surfaceCells('threat', {surface, control: control(1)})[2].height,
        none: surfaceCells('threat', {surface, control: null}),
        sides: surfaceCells('space', {control: control(1)}).map(cell => cell.side),
        blended: controlAt([at(0, 'home', 20), at(400, 'home', 60)], 100).control,
        turnover: controlAt([at(0, 'home', 20), at(400, 'away', 60)], 100).control,
        empty: surfaceCells('threat', {surface, control: {...control(1), reachable: [true,true,false]}})[2],
        change: alignedControl(control(1), {possession_group: 'away team', x: 2, y: 1}),
        gap: controlAt([at(0, 'home', 20)], 900)};
    }""")
    assert result["empty"] is None and result["change"] is None
    assert result["right"] == [0, None, 0.5] and result["left"] == [1, None, 0]
    assert result["height"] == pytest.approx(0.5)
    assert result["none"] is None and result["gap"] is None
    assert result["sides"] == ["home", "home", "away"]
    assert result["blended"] == [30] and result["turnover"] == [20]


def test_scrolling_flies_from_the_cover_to_the_pitch_and_back(browser, static_url, layer_payloads):  # noqa: F811
    """The scroll position is the only state: it moves the camera, the title and which controls can be used."""
    page = open_app(browser, static_url, layer_payloads, "#/insights")
    sample(page)
    stage = page.locator("#arenaStage")
    progress = "Number(getComputedStyle(document.querySelector('#descent')).getPropertyValue('--descent'))"
    assert page.evaluate(progress) == 0 and stage.get_attribute("data-docked") == "false"
    inert = "() => ['.arena-ui', '.cover'].map(part => document.querySelector(part).inert)"
    assert page.evaluate(inert) == [True, False]
    page.evaluate("window.scrollTo({top: 300, behavior: 'instant'})")
    page.wait_for_function(f"{progress} > .05 && {progress} < 1")
    page.get_by_role("button", name="Enter the match").click()
    page.wait_for_function("document.documentElement.dataset.docked === 'true'")
    assert page.title() == "Match in 3D · Pose2Pitch"
    assert page.evaluate(inert) == [False, True]
    page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
    page.wait_for_function("document.documentElement.dataset.docked === 'false'")
    assert page.url.endswith("#/insights") and page.title() == "Step inside the match · Pose2Pitch"
    assert page.errors == []
    page.close()


def test_threat_replaces_the_grass_and_stays_in_the_link(browser, static_url, layer_payloads):  # noqa: F811
    """Squares cover the pitch, the 3D form is one click away, and grass returns the previous camera."""
    page = open_app(browser, static_url, layer_payloads, linked(layer_payloads)[0] + "&camera=chase")
    sample(page)
    pitch = page.locator("#arenaPitch")
    threat = page.locator('[name="surface"][value="threat"]')
    page.wait_for_function("!document.querySelector('[name=surface][value=threat]').disabled")
    grass = pitch.evaluate("el => el.toDataURL()")
    threat.check()
    pressed = page.locator('[data-camera][aria-pressed="true"]')
    assert pressed.get_attribute("data-camera") == "broadcast"  # the chase camera cannot see the surface
    assert page.locator("#surfaceLegend").is_visible() and "layer=threat" in page.url
    assert pitch.evaluate("el => el.toDataURL()") != grass
    page.get_by_role("button", name="3D, moving", exact=True).click()
    assert "layer=threat&relief=1" in page.url
    page.locator('[name="surface"][value="grass"]').check()
    assert pressed.get_attribute("data-camera") == "chase"
    assert page.locator("#surfaceLegend").is_hidden() and "&layer=" not in page.url
    assert page.errors == []
    page.close()


def test_flagged_limb_changes_colour_on_the_body_and_can_be_hidden(browser, static_url, layer_payloads):  # noqa: F811
    """The signal is on the player, in the drawer and in words that do not claim a prediction."""
    page = open_app(browser, static_url, layer_payloads, linked(layer_payloads)[0] + "&camera=chase")
    sample(page)
    pitch = page.locator("#arenaPitch")
    page.wait_for_function("!document.querySelector('#layerLoad').disabled")
    page.get_by_role("tab", name="Body load", exact=True).click()
    now = page.locator("[data-now] li")
    assert now.get_attribute("data-level") == "high"
    assert "Hard braking, right leg" in now.inner_text() and "nearly straight" in now.inner_text()
    assert "doesn't predict an injury" in page.locator(".load-promise").inner_text()
    marked = pitch.evaluate("el => el.toDataURL()")
    page.locator("#layerLoad").uncheck()
    assert pitch.evaluate("el => el.toDataURL()") != marked
    assert page.errors == []
    page.close()


def test_drawer_collapses_and_its_tabs_work_by_keyboard(browser, static_url, layer_payloads):  # noqa: F811
    """Live data opens, closes and switches tabs while the pitch stays on the same moment."""
    page = open_app(browser, static_url, layer_payloads, linked(layer_payloads)[0])
    clock = sample(page)
    page.wait_for_function("document.querySelector('[data-share=home]').textContent === '75%'")
    assert page.locator('[data-row="distance"] td').all_inner_texts() == ["1.5 km", "1.2 km"]
    page.get_by_role("tab", name="Match", exact=True).focus()
    page.keyboard.press("ArrowRight")
    assert page.evaluate("document.activeElement.id") == "tabPlayer"
    assert page.locator("#arenaAnalysis").is_visible() and page.locator("#panelMatch").is_hidden()
    toggle = page.get_by_role("button", name="Live data", exact=True)
    toggle.click()
    assert toggle.get_attribute("aria-expanded") == "false" and page.locator("#drawerBody").is_hidden()
    assert sample(page) == clock
    assert page.errors == []
    page.close()


def test_using_the_controls_never_scrolls_the_page_off_the_pitch(browser, static_url, layer_payloads):  # noqa: F811
    """Clicking or focusing a control at the edge of the stage leaves the page where it is."""
    page = open_app(browser, static_url, layer_payloads, linked(layer_payloads)[0])
    sample(page)
    place = page.evaluate("scrollY")
    for camera in ("player", "broadcast", "map", "chase"):
        page.locator(f'[data-camera="{camera}"]').click()
        assert page.evaluate("scrollY") == place, camera
    for _ in range(12):
        page.keyboard.press("Tab")
        assert page.evaluate("scrollY") == place, page.evaluate("document.activeElement.outerHTML.slice(0, 80)")
    assert page.evaluate("document.documentElement.dataset.docked") == "true"
    assert page.errors == []
    page.close()


def test_full_screen_keeps_the_pitch_and_its_controls(browser, static_url, layer_payloads):  # noqa: F811
    """Entering and leaving full screen never returns the visitor to the cover."""
    page = open_app(browser, static_url, layer_payloads, linked(layer_payloads)[0])
    sample(page)
    for active in (True, False):
        page.locator("#arenaFull").click()
        # The browser changes fullscreenElement before dispatching fullscreenchange.
        # Wait for the app's handler and the following scroll measurement before checking the pitch.
        page.wait_for_function(
            """active => Boolean(document.fullscreenElement) === active &&
                document.querySelector('#arenaFull').getAttribute('aria-label') ===
                    (active ? 'Leave full screen' : 'Enter full screen')""",
            arg=active,
        )
        page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))")
        assert page.evaluate("document.documentElement.dataset.docked") == "true"
        assert page.locator("#arenaPlay").is_visible()
    assert page.evaluate("location.hash").startswith("#/arena")
    assert page.errors == []
    page.close()


def test_overhead_map_shows_the_flat_layer(browser, static_url, layer_payloads):  # noqa: F811
    """The 2D map draws the threat squares, and the 3D form returns to a camera that can show it."""
    page = open_app(browser, static_url, layer_payloads, linked(layer_payloads)[0])
    sample(page)
    page.locator('[data-camera="map"]').click()
    picture = "document.querySelector('#arenaMap').toDataURL()"
    grass = page.evaluate(picture)
    page.locator('[name="surface"][value="threat"]').check()
    page.wait_for_timeout(300)
    assert page.evaluate(picture) != grass
    assert page.locator('[data-camera="map"]').get_attribute("aria-pressed") == "true"
    assert "camera=map" in page.evaluate("location.hash") and "layer=threat" in page.evaluate("location.hash")
    page.locator('[data-relief="true"]').click()
    assert page.locator('[data-camera="broadcast"]').get_attribute("aria-pressed") == "true"
    assert page.errors == []
    page.close()


def test_missing_layers_leave_the_replay_working(browser, static_url, arena_payloads):  # noqa: F811
    """Without the layer services the replay runs and the affected controls are switched off."""
    page = open_app(browser, static_url, arena_payloads, linked(arena_payloads)[0] + "&layer=threat")
    sample(page)
    page.wait_for_function("document.querySelector('[name=surface][value=threat]').disabled")
    assert page.locator('[name="surface"][value="grass"]').is_checked()
    assert page.locator("#layerLoad").is_disabled()
    assert page.locator("#panelMatch").get_attribute("data-state") == "unavailable"
    page.locator("#arenaForward").click()
    assert page.errors == []
    page.close()


def test_pass_arcs_live_from_release_to_fade_and_colour_by_threat(modules):
    """A pass shows while the ball flies and for a moment after; more threat means a hotter colour."""
    result = modules.evaluate("""async () => {
      const {activePasses, flightMs, readPasses, threatColour} = await import('/js/model-marks.js');
      const passes = readPasses({fields: ['clock_ms', 'side', 'passer_id', 'target_id', 'completed', 'threat',
        'start_x', 'start_y', 'end_x', 'end_y'], passes: [[1000, 'home', 1, 2, true, .01, 0, 0, 16, 0],
        [9000, 'away', 3, 4, false, null, 0, 0, 3, 0]]});
      const flight = flightMs(passes[0]);
      const at = clock => activePasses(passes, clock).map(p => p.clock_ms);
      return {flight, short: flightMs(passes[1]), before: at(999), flying: at(1500), landed: at(1000 + flight + 1000),
        gone: at(1000 + flight + 1200), cool: threatColour(.001).g, hot: threatColour(.2).g,
        none: threatColour(null).g};
    }""")
    assert result["flight"] == 1000 and result["short"] == 350
    assert result["before"] == [] and result["flying"] == [1000] and result["landed"] == [1000] and result["gone"] == []
    assert result["hot"] < result["cool"] <= result["none"]


def test_reach_ring_uses_a_complete_causal_velocity_window(modules):
    """Five samples over 400 ms give the velocity; one missing sample means no ring at all."""
    result = modules.evaluate("""async () => {
      const {causalVelocity, reachDisk} = await import('/js/model-marks.js');
      const frame = (clock, x) => ({clock_ms: clock, players: x == null ? [] : [{player_id: 7, x, y: 0}]});
      const full = [0, 100, 200, 300, 400].map(c => frame(c, c / 100));
      const gap = [frame(0, 0), frame(100, 1), frame(200, null), frame(300, 3), frame(400, 4)];
      const state = causalVelocity(full, 7, 400);
      const reach = {horizon_s: 1, reaction_s: .2, max_speed_mps: 10, max_accel_mps2: 7};
      const still = reachDisk({x: 0, y: 0, vx: 0, vy: 0}, reach);
      return {state, missing: causalVelocity(gap, 7, 400), disk: reachDisk(state, reach), still};
    }""")
    assert result["missing"] is None
    assert abs(result["state"]["vx"] - 10) < 1e-9 and result["state"]["x"] == 4
    assert result["disk"]["x"] > 4 and result["disk"]["y"] == 0
    assert result["still"]["x"] == 0 and 0 < result["still"]["radius"] < 8


def test_relief_eases_on_pause_and_finishes_at_the_exact_value(modules):
    """Style transitions work without advancing the playhead. A missing grid clears old heights."""
    result = modules.evaluate("""async () => {
      const {PitchLayers} = await import('/js/pitch-layers.js');
      const THREE = await import('/js/vendor/three.module.min.js');
      const owner = {scene: new THREE.Scene(), material: m => m, geometry: g => g};
      const layer = new PitchLayers(owner, {columns: 1, rows: 1});
      layer.length = 5; layer.width = 5;
      const cells = [{level: 1, height: 1, side: 'home'}];
      const draw = (grid, now) => { layer.draw(grid, now); return layer.height[0]; };
      layer.set('threat', true, true);
      const start = layer.start;
      const first = [0, 210, 420].map(dt => draw(cells, start + dt));
      layer.set('space', true, true);
      const next = draw(cells, layer.start + 420);
      const missing = draw(null, layer.start);
      layer.set('threat', true, true);
      const late = layer.start + 1000;
      const delayed = [draw(null, late), draw(cells, late + 1000), draw(cells, late + 1210)];
      layer.draw(cells, late + 1211, true);
      const reduced = layer.height[0];
      layer.dispose();
      return {first, next, missing, delayed, reduced};
    }""")
    assert result["first"] == pytest.approx([0, 0.75, 1.5])
    assert result["next"] == pytest.approx(0.9)
    assert result["missing"] == 0
    assert result["delayed"] == pytest.approx([0, 0, 0.75])
    assert result["reduced"] == 1.5
