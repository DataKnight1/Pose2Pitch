"""Arena readout — isolated, period-aware browser tests with synthetic tracking and pose."""

import pytest

from test_pose_viewer import JOINTS, browser, static_url


@pytest.fixture
def hud(browser, static_url):
    """Render a compact HUD, retaining full control over the order of API responses."""
    page = browser.new_page(viewport={"width": 375, "height": 720})
    page.route(
        "**/hud-test",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""
                <link rel="stylesheet" href="/css/app.css">
                <link rel="stylesheet" href="/css/tokens.css">
                <link rel="stylesheet" href="/css/arena-analysis.css">
                <div id="host" style="width:270px"></div>
            """,
        ),
    )
    page.goto(static_url + "/hud-test")
    page.evaluate(
        """async skeleton => {
          const {createArenaAnalysis} = await import('/js/arena-analysis.js');
          const {PoseBuffer} = await import('/js/pose-buffer.js');
          const samples = [2700000,2700040].map((timestamp_ms,i) => ({
            timestamp_ms, period:2, player_id:1, skeleton,
            pose:{pose_confidence:i ? 42 : 86, avg_error_cm:i ? 30 : 5, trunk_lean_deg:i ? 9 : 1, stance_width_m:0.65}
          }));
          const players = [{player_id:1, number:10, short_name:'One'}, {player_id:2, number:12, short_name:'<Two>'}];
          window.frame = {period:2, timestamp_ms:2700000, poseBuffer:new PoseBuffer(samples), players:[
            {player_id:1, x:0, y:0, is_detected:true, speed_mps:0},
            {player_id:2, x:0, y:1, is_detected:false, speed_mps:null},
          ]};
          window.input = {matchId:1925299, playerId:1, meta:{players}, frame, playing:true};
          window.hud = createArenaAnalysis(document.querySelector('#host'), {
            onPause() { input.playing = false; hud.update(input); }
          });
          window.requests = [];
          window.fetch = (url, {signal}) => new Promise(resolve => {
            requests.push({url, signal, reply: body => resolve(new Response(JSON.stringify(body)))});
          });
          hud.update(input);
        }""",
        JOINTS,
    )
    yield page
    page.close()


def test_body_reuses_display_buffer_and_preserves_nulls(hud):
    """Spin only the illustration and check interpolation, error, tracking and missing states."""
    from playwright.sync_api import expect

    pose = hud.get_by_role("slider", name="Rotate pose")
    expect(hud.locator(".hud-speed")).to_have_text("0.0 km/h")
    expect(hud.locator(".hud-alignment")).to_contain_text("Measured pose")
    before = pose.evaluate("el => el.toDataURL()")
    pose.press("ArrowRight")
    assert pose.evaluate("el => el.toDataURL()") != before
    hud.evaluate("frame.pose_timestamp_ms = 2700010; hud.update(input)")
    expect(hud.locator(".hud-alignment")).to_contain_text("Interpolated pose")
    expect(hud.locator(".hud-confidence")).to_have_text("Low confidence 42%, mean p90 error 30.0 cm")
    expect(hud.locator(".hud-lean")).to_have_text("1.0°")
    hud.evaluate("frame.period = 1; hud.update(input)")
    expect(pose).to_be_hidden()
    expect(hud.locator(".hud-missing")).to_be_visible()
    expect(hud.locator(".hud-lean")).to_have_text("Unavailable")
    hud.evaluate("input.playerId = 2; hud.update(input)")
    expect(hud.locator(".hud-name")).to_have_text("<Two>")
    expect(hud.locator(".hud-detection")).to_have_text("XY extrapolated")
    expect(hud.locator(".hud-speed")).to_have_text("Unavailable")
    assert hud.evaluate("requests.length") == 0


def test_frozen_frame_rejects_late_or_mismatched_results(hud):
    """Reject late responses, mismatched source periods, and model readouts during playback."""
    from playwright.sync_api import expect

    results = hud.locator(".hud-results")
    hud.get_by_role("button", name="Twin").click()
    hud.wait_for_function("requests.length === 1")
    assert not hud.evaluate("input.playing")
    assert hud.evaluate("requests[0].url") == (
        "/api/matches/1925299/defensive-twin?period=2&timestamp_ms=2700000&player_id=1"
    )
    hud.get_by_role("button", name="Passes").click()
    hud.wait_for_function("requests.length === 2")
    assert hud.evaluate("requests[0].signal.aborted")
    assert hud.evaluate("requests[1].url") == "/api/matches/1925299/players/1/options?period=2&timestamp_ms=2700000"
    hud.evaluate("""() => {
      requests[1].reply({status:'available',period:2,timestamp_ms:2700000,match_id:1925299,player_id:1,
        model_versions:{options:'opportunities_v1'}, options:[{receiver_id:2,line_margin_s:null,feasible:null}]});
    }""")
    expect(results).to_contain_text("Experimental")
    hud.evaluate("requests[0].reply({status:'unavailable', reason:'late'})")
    expect(hud.get_by_role("rowheader", name="<Two>")).to_be_visible()
    expect(hud.get_by_role("cell", name="Unknown")).to_be_visible()
    assert results.evaluate("el => el.scrollWidth <= el.clientWidth")
    hud.evaluate("input.playerId = 2; hud.update(input)")
    hud.wait_for_function("requests.length === 3")
    hud.evaluate("""requests[2].reply({status:'available',period:1,timestamp_ms:2700000,match_id:1925299,
      player_id:2, options:[]})""")
    expect(results).to_have_text("No model output for this sample.")
    hud.evaluate("input.playing = true; hud.update(input)")
    expect(results).to_be_hidden()
    expect(hud.get_by_role("button", name="Body")).to_have_attribute("aria-pressed", "true")
    hud.evaluate("hud.destroy()")
    expect(hud.locator(".arena-hud")).to_have_count(0)
