"""The match page (docs/architecture.md) in Chromium on the synthetic official-format fixture."""

import re

import pytest
from fastapi.testclient import TestClient

from test_episodes import M, store  # noqa: F401
from test_pose_viewer import browser, static_url  # noqa: F401
from test_ux_browser import api_payloads, open_app  # noqa: F401

SEGMENT = f"/api/matches/{M}/segment"


@pytest.fixture
def arena_payloads(store, api_payloads):  # noqa: F811
    """Add the pose-enabled playback window that the Arena requests to the captured API responses."""
    from pose2pitch.api.server import app

    api_payloads[SEGMENT] = (
        TestClient(app)
        .get(SEGMENT, params={"start_ms": 0, "duration_ms": 60000, "include_pose": True, "timebase": "playback"})
        .json()
    )
    assert api_payloads[SEGMENT]["frames"] and api_payloads[SEGMENT]["pose_schema_version"] == "1"
    return api_payloads


def sample(page):
    """Playback clock of the source sample on screen."""
    page.wait_for_function("document.querySelector('#arenaStage').dataset.sample")
    return int(page.locator("#arenaStage").get_attribute("data-sample"))


def linked(payloads, index=3):
    """Hash for one exact source sample, with a tracked player."""
    frame = payloads[SEGMENT]["frames"][index]
    player = frame["players"][0]["player_id"]
    return f"#/arena?match={M}&period={frame['period']}&t={frame['timestamp_ms']}&player={player}", frame, player


def test_the_cover_enters_the_match_in_play(browser, static_url, arena_payloads):  # noqa: F811
    """A match chosen on the cover opens in play on a tracked player and keeps a shareable address."""
    page = open_app(browser, static_url, arena_payloads, "#/insights")
    entry = page.locator(".arena-match").first
    assert entry.get_attribute("href") == f"#/arena?match={M}"
    entry.click()
    first = sample(page)
    page.wait_for_function("document.documentElement.dataset.docked === 'true'")
    assert page.title() == "Match in 3D · Pose2Pitch"
    # The fixture ends seconds after the entry point, so let the replay stop there and start it again.
    play = page.locator("#arenaPlay")
    page.wait_for_function("document.querySelector('#arenaPlay').getAttribute('aria-label') === 'Play'")
    last = sample(page)
    assert last > first
    play.click()
    page.wait_for_function("at => Number(document.querySelector('#arenaStage').dataset.sample) < at", arg=first)
    assert play.get_attribute("aria-label") == "Pause"
    play.click()
    assert play.get_attribute("aria-label") == "Play"
    assert re.search(rf"#/arena\?match={M}&period=\d&t=\d+&player=\d+$", page.url)
    assert page.locator("#arenaAlignment").text_content() == "Source tracking sample"
    assert page.errors == []
    page.close()


def test_linked_sample_is_exact_and_survives_navigation(browser, static_url, arena_payloads):  # noqa: F811
    """Recover the linked sample paused, pass it to the other tools, and return to it from a bare route."""
    hash_, frame, player = linked(arena_payloads)
    page = open_app(browser, static_url, arena_payloads, hash_ + "&camera=map")
    assert sample(page) == frame["clock_ms"]
    assert page.locator("#arenaPlay").get_attribute("aria-label") == "Play"
    assert page.locator("#arenaPlayer").get_attribute("value") == str(player)
    assert page.locator("#arenaStage").get_attribute("data-view") == "map"
    context = f"match={M}&period={frame['period']}&t={frame['timestamp_ms']}&player={player}"
    assert page.locator("#arenaTwin").get_attribute("href") == f"#/twin?{context}"
    assert f"clock={frame['clock_ms']}" in page.locator('.p2p-nav [data-route="source"]').get_attribute("href")
    page.locator('.p2p-nav a[data-route="twin"]').click()
    page.wait_for_selector("#matchReport[open] #twinView")
    assert sample(page) == frame["clock_ms"]
    assert page.locator("#arenaPitch").get_attribute("data-match-renderer") == "three"
    page.keyboard.press("Escape")
    page.wait_for_selector("#matchReport", state="hidden")
    page.wait_for_function("location.hash.startsWith('#/arena?')")
    assert sample(page) == frame["clock_ms"]
    assert page.url.endswith(f"{context}&camera=map")
    # Apply another sample from an open report, without specifying a camera in the link.
    page.locator("#arenaTwin").click()
    page.wait_for_selector("#matchReport[open] #twinView")
    target, other, _ = linked(arena_payloads, index=4)
    page.evaluate("target => { location.hash = target; }", target)
    page.wait_for_selector(f'#arenaStage[data-sample="{other["clock_ms"]}"]')
    assert page.locator("#arenaStage").get_attribute("data-view") == "map"
    assert page.locator("#arenaPlay").get_attribute("aria-label") == "Play"
    assert page.url.endswith("&camera=map")
    assert page.errors == []
    page.close()


def test_clicking_a_player_keeps_the_chase_camera_and_dragging_releases_it(
    browser,  # noqa: F811
    static_url,  # noqa: F811
    arena_payloads,
):
    """A click on the pitch is a selection. Only a drag hands the camera to the user."""
    page = open_app(browser, static_url, arena_payloads, linked(arena_payloads)[0] + "&camera=chase")
    sample(page)
    pitch = page.locator("#arenaPitch")
    assert pitch.get_attribute("data-match-renderer") == "three"
    pressed = page.locator('[data-camera][aria-pressed="true"]')
    page.mouse.click(620, 480)
    assert pressed.get_attribute("data-camera") == "chase"
    page.mouse.move(620, 480)
    page.mouse.down()
    page.mouse.move(720, 500, steps=8)
    page.mouse.up()
    assert pressed.get_attribute("data-camera") == "broadcast"
    assert pitch.get_attribute("data-camera-mode") == "free"
    assert "camera=" not in page.url
    page.get_by_role("button", name="Chase", exact=True).click()
    assert pressed.get_attribute("data-camera") == "chase" and "camera=chase" in page.url
    assert page.errors == []
    page.close()


def test_keyboard_steps_exact_samples_and_orbit_keeps_its_arrows(browser, static_url, arena_payloads):  # noqa: F811
    """Arrows move by one tracking sample, form controls keep their keys, and Orbit uses arrows to turn."""
    hash_, frame, _ = linked(arena_payloads)
    frames = arena_payloads[SEGMENT]["frames"]
    page = open_app(browser, static_url, arena_payloads, hash_)
    assert sample(page) == frame["clock_ms"]
    page.keyboard.press("ArrowRight")
    assert sample(page) == frames[4]["clock_ms"]
    page.keyboard.press("ArrowLeft")
    assert sample(page) == frames[3]["clock_ms"]
    page.locator("#arenaRate").focus()
    page.keyboard.press("ArrowRight")
    assert sample(page) == frames[3]["clock_ms"]
    page.locator('[data-camera="broadcast"]').click()
    pitch = page.locator("#arenaPitch")
    before = pitch.evaluate("el => el.toDataURL()")
    pitch.press("ArrowRight")
    assert sample(page) == frames[3]["clock_ms"] and pitch.evaluate("el => el.toDataURL()") != before
    assert page.errors == []
    page.close()


def test_missing_ball_and_failed_windows_are_explained(browser, static_url, arena_payloads):  # noqa: F811
    """Use the overview without a ball, and turn a failed request into one working retry."""
    hash_, frame, _ = linked(arena_payloads)
    frame["ball"].update({"x": None, "y": None, "z": None})
    failing = {SEGMENT}
    page = open_app(browser, static_url, arena_payloads, hash_ + "&camera=chase", fail=failing)
    alert = page.locator("#arenaError")
    alert.wait_for(state="visible")
    assert "Store offline (test)" in alert.inner_text()
    failing.clear()
    page.get_by_role("button", name="Retry", exact=True).click()
    assert sample(page) == frame["clock_ms"]
    assert alert.is_hidden()
    assert "Ball missing" in page.locator("#arenaCameraInfo").text_content()
    assert page.locator("#arenaBall").text_content() == "Ball not tracked"
    assert page.errors == []
    page.close()


def test_reduced_motion_starts_paused_and_layouts_fit(browser, static_url, arena_payloads):  # noqa: F811
    """No automatic playback with reduced motion, and no horizontal overflow from phone to desktop."""
    for width, height in ((1920, 1080), (1440, 900), (1024, 768), (768, 1024), (390, 844), (375, 812)):
        page = open_app(browser, static_url, arena_payloads, f"#/arena?match={M}", width, height, reduced=True)
        sample(page)
        assert page.locator("#arenaPlay").get_attribute("aria-label") == "Play"
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        dock, toolbar = page.locator(".arena-dock").bounding_box(), page.locator(".arena-toolbar").bounding_box()
        assert toolbar["y"] + toolbar["height"] < dock["y"] and dock["y"] + dock["height"] <= height
        assert page.errors == []
        page.close()


def test_without_webgl_the_tracking_map_takes_over(browser, static_url, arena_payloads):  # noqa: F811
    """Keep the match usable and say why 3D is missing."""
    page = open_app(browser, static_url, arena_payloads, "#/insights")
    page.evaluate("""() => {
      const original = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
        return /webgl/.test(kind) ? null : original.call(this, kind, ...rest);
      };
    }""")
    page.evaluate("hash => { location.hash = hash; }", linked(arena_payloads)[0])
    sample(page)
    assert page.locator("#arenaStage").get_attribute("data-view") == "map"
    assert "3D is unavailable" in page.locator("#arenaNotice").inner_text()
    assert page.locator('[data-camera="chase"]').is_disabled()
    page.locator("#arenaForward").click()
    assert page.errors == []
    page.close()


def test_camera_holds_the_horizon_and_glides_to_the_exact_view(browser, static_url):  # noqa: F811
    """Keep a high ball inside the frame without staring upwards, and converge on the unsmoothed camera."""
    page = browser.new_page(viewport={"width": 1000, "height": 700})
    page.route("**/arena-scene", lambda r: r.fulfill(body="<canvas id=c></canvas>", content_type="text/html"))
    page.goto(static_url + "/arena-scene")
    result = page.evaluate("""async () => {
      const {Match3D} = await import('/js/match3d.js');
      const canvas = document.querySelector('#c');
      canvas.style.cssText = 'width:1000px;height:700px;display:block';
      const scene = new Match3D(canvas);
      const meta = {players: [{player_id: 1, team_id: 1}], teams: [{team_id: 1, side: 'home'}]};
      const at = (z, y = 0) => ({period: 1, timestamp_ms: 0, players: [{player_id: 1, x: 0, y: 0, is_detected: true}],
        ball: {x: 12, y, z}});
      const draw = (frame, camera, glide = 0) =>
        scene.update({meta, frame, selectedId: 1, immersive: true, camera, glide});
      const pitch = () => {
        const d = scene.controls.target.clone().sub(scene.camera.position);
        return Math.atan2(d.y, Math.hypot(d.x, d.z)) * 180 / Math.PI;
      };
      const state = () => [...scene.camera.position.toArray(), ...scene.controls.target.toArray()];
      const out = {};
      draw(at(0), 'player');
      out.ground = pitch();
      draw(at(12), 'player');
      out.high = pitch();
      out.ballInView = Boolean(scene.project(scene.ball.position));
      draw(at(0, 12), 'chase');
      const exact = state();
      draw(at(0, -12), 'chase');
      draw(at(0, 12), 'chase', 16);
      out.first = Math.max(...state().map((v, i) => Math.abs(v - exact[i])));
      for (let i = 0; i < 400; i++) draw(at(0, 12), 'chase', 16);
      out.settled = Math.max(...state().map((v, i) => Math.abs(v - exact[i])));
      scene.dispose();
      return out;
    }""")
    assert -14 <= result["ground"] <= 5
    assert 5 < result["high"] < 25 and result["ballInView"]
    assert result["first"] > 1 and result["settled"] < 0.01
    page.close()


def test_auto_entry_and_physical_report(browser, static_url, arena_payloads, store):  # noqa: F811
    """Automatic landing, player filters and profile actions share one paused match."""
    from pose2pitch.api.server import app

    client = TestClient(app)
    path = f"/api/matches/{M}/performance-review"
    review = arena_payloads[path] = client.get(path).json()
    for player in review["players"]:
        endpoint = f"/api/matches/{M}/players/{player['player_id']}/running-posture"
        arena_payloads[endpoint] = client.get(endpoint).json()
    page = open_app(browser, static_url, arena_payloads, "", width=390, height=844, reduced=True)
    page.wait_for_selector("#arenaStage[data-docked=true][data-sample]")
    before = sample(page)
    page.locator("#menuToggle").click()
    page.locator('#mobileMenu [data-route="demand"]').click()
    page.wait_for_selector(".run-bands article")
    assert page.locator(".compare-line").count() == 6
    totals = page.locator(".team-comparison").inner_text()
    page.locator(".run-filter input").fill("no such player")
    assert page.locator(".run-scroll tbody").inner_text() == "No matching players."
    page.locator(".run-filter input").fill("")
    page.locator('[data-sort="hsr"]').click()
    assert page.locator(".team-comparison").inner_text() == totals
    button = page.locator("[data-athlete]").last
    player_id = button.get_attribute("data-athlete")
    button.click()
    page.locator(".run-heading button").click()
    assert page.locator("#arenaPlayer").get_attribute("value") == player_id
    assert sample(page) == before
    assert page.locator(".hud-axis").is_visible()
    assert not page.errors
    page.close()


def test_first_paint_while_the_stadium_module_is_loading(browser, static_url):  # noqa: F811
    """A slow module must not expose the site shell ahead of the animated pitch."""
    page = browser.new_page()
    pending = []
    page.route("**/js/arena.js", lambda route: pending.append(route))
    page.route("**/api/**", lambda route: route.fulfill(json=[]))
    page.goto(static_url + "/", wait_until="domcontentloaded")
    page.wait_for_selector("#opening")
    assert page.locator(".p2p-header").is_hidden()
    assert page.locator("#opening").evaluate("el => getComputedStyle(el, '::before').animationName") == "approach"
    assert pending
    pending[0].continue_()
    page.wait_for_selector("#opening", state="hidden")
    page.wait_for_selector("#arenaStage[data-docked=true]")
    assert page.locator(".p2p-header").is_visible()
    page.close()
