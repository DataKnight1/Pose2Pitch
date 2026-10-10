"""Real-browser checks for the offline pose renderer; no external match data."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading

import pytest


ROOT = Path(__file__).resolve().parents[1]
JOINTS = {
    "nose": [0, -0.04, 1.76],
    "neck": [0, 0, 1.53],
    "lShoulder": [-0.21, 0, 1.48],
    "rShoulder": [0.21, 0, 1.48],
    "lElbow": [-0.32, -0.04, 1.19],
    "rElbow": [0.34, 0.04, 1.18],
    "lWrist": [-0.38, -0.19, 0.99],
    "rWrist": [0.36, -0.13, 0.94],
    "midHip": [0, 0, 0.94],
    "lHip": [-0.13, 0, 0.94],
    "rHip": [0.13, 0, 0.94],
    "lKnee": [-0.19, -0.12, 0.52],
    "rKnee": [0.18, 0.12, 0.54],
    "lAnkle": [-0.22, 0, 0.08],
    "rAnkle": [0.23, 0.25, 0.09],
    "lHeel": [-0.22, 0.05, 0.04],
    "rHeel": [0.23, 0.3, 0.04],
    "lBigToe": [-0.22, -0.17, 0.03],
    "rBigToe": [0.23, 0.08, 0.03],
}


@pytest.fixture(scope="module")
def static_url():
    """Local HTTP server for `web/` (quiet), yielding its base URL."""

    class QuietHandler(SimpleHTTPRequestHandler):
        """Static file handler without request logging."""

        def log_message(self, *_args):
            """Suppress the per-request log line."""
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(ROOT / "web")))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture(scope="module")
def browser():
    """Headless Chromium (the test is skipped without Playwright)."""
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--enable-unsafe-swiftshader"])
        yield browser
        browser.close()


@pytest.fixture
def page(browser, static_url):
    """Browser page with an isolated DOM that loads the pose renderer."""
    page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
    # Serve an isolated DOM so parent app changes cannot affect this renderer's tests.
    page.route(
        "**/pose-test",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""
        <style>body{margin:0;background:#101817}canvas{display:block;width:480px;height:420px;max-width:100%}</style>
        <canvas id="pose"></canvas><canvas id="mini" style="width:180px;height:220px"></canvas>
    """,
        ),
    )
    page.goto(static_url + "/pose-test")
    page.evaluate(
        """async (joints) => {
        window.poseModule = await import('/js/pose.js');
        window.pose3d = await import('/js/pose3d.js');
        window.joints = joints;
        window.canvas = document.querySelector('#pose');
    }""",
        JOINTS,
    )
    yield page
    page.close()


def draw(page, view="3d"):
    """Draw the fixture skeleton in the given view."""
    page.evaluate(
        """view => poseModule.drawPose(canvas,
        {joints, pose_confidence: 82, avg_error_cm: 6.9}, view)""",
        view,
    )


def pixels(page):
    """Canvas content as a data URL (to compare renders)."""
    return page.evaluate("canvas.toDataURL()")


def test_pose_normalization_keeps_missing_missing(page):
    result = page.evaluate("""() => {
        const raw = {lHip:[9,20,1], rHip:[11,20,1], lKnee:[9,20,0.5],
            rKnee:[null,20,0.5], nose:[1,2,NaN], neck:[1,'2',3]};
        const pose = pose3d.normalizePose({joints: raw, pose_confidence: 0, avg_error_cm: 35});
        return {keys:Object.keys(pose.points), hip:pose.points.lHip.toArray(),
            confidence:pose.confidence, error:pose.errorCm, input:raw.lHip};
    }""")
    assert set(result["keys"]) == {"lHip", "rHip", "lKnee"}
    assert result["hip"] == [-1, 1, 0]
    assert result["input"] == [9, 20, 1]
    assert result["confidence"] == 0
    assert result["error"] == 35


def test_presets_orbit_zoom_and_playback_camera_persistence(page, tmp_path):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    frames = []
    for view in ["front", "side", "top", "3d"]:
        draw(page, view)
        assert page.locator("#pose").get_attribute("data-pose-renderer") == "three"
        frames.append(pixels(page))
    assert len(set(frames)) == 4
    page.mouse.move(230, 200)
    page.mouse.down()
    page.mouse.move(330, 240, steps=12)
    page.mouse.up()
    orbit = pixels(page)
    assert orbit != frames[-1]
    draw(page)
    assert pixels(page) == orbit, "A repeated frame must not reset the orbit camera"
    page.mouse.wheel(0, -250)
    page.wait_for_timeout(100)
    assert pixels(page) != orbit
    page.locator("#pose").screenshot(path=str(tmp_path / "pose-desktop.png"))
    page.locator("#pose").press("Home")
    assert pixels(page) == frames[-1]
    page.evaluate("joints.lWrist[2] += 0.4")
    draw(page)
    assert pixels(page) != frames[-1], "New measured poses must update geometry"
    assert not errors


def test_mobile_visible_geometry_and_missing_states(page, tmp_path):
    page.set_viewport_size({"width": 360, "height": 780})
    draw(page)
    colors = page.evaluate("""() => {
        const {data, width, height} = canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height);
        let left=0, right=0;
        for(let y=55; y<height-45; y++) for(let x=15; x<width-15; x++) {
            const i=(y*width+x)*4;
            if(data[i+1]>100 && data[i+2]>100 && data[i+1]>data[i]*1.3) left++;
            if(data[i]>140 && data[i]>data[i+1]*1.15 && data[i+1]>65) right++;
        }
        return {left,right};
    }""")
    assert colors["left"] > 100 and colors["right"] > 100, "Both limbs must render inside the frame"
    page.locator("#pose").screenshot(path=str(tmp_path / "pose-mobile.png"))
    present = pixels(page)
    page.evaluate("poseModule.drawPose(canvas, null, '3d')")
    assert page.locator("#pose").get_attribute("data-pose-status") == "missing"
    assert "unavailable" in page.locator("#pose").get_attribute("aria-label").lower()
    assert pixels(page) != present
    draw(page)
    assert pixels(page) == present
    page.evaluate("poseModule.drawPose(canvas, {joints: {lWrist:joints.lWrist}}, '3d')")
    assert page.locator("#pose").get_attribute("data-pose-status") == "partial"


def test_resize_hidden_tab_mini_and_disposal(page):
    draw(page)
    page.evaluate("canvas.style.display='none'")
    draw(page, "side")
    page.evaluate("canvas.style.width='300px';canvas.style.height='330px';canvas.style.display='block'")
    page.wait_for_function("canvas.width === 300 && canvas.height === 330")
    page.evaluate("poseModule.drawPose(document.querySelector('#mini'), joints, 'front', true)")
    assert page.locator("#mini").get_attribute("data-pose-renderer") == "three"
    page.evaluate("poseModule.disposePose(canvas)")
    draw(page)
    assert page.locator("#pose").get_attribute("data-pose-renderer") == "three"


def test_webgl_failure_is_honest_and_does_not_throw(page):
    page.evaluate("""() => {
        const original = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function(kind, ...args) {
            return kind.startsWith('webgl') ? null : original.call(this, kind, ...args);
        };
    }""")
    draw(page)
    assert page.locator("#pose").get_attribute("data-pose-renderer") == "unavailable"
    assert "3D unavailable" in page.locator("#pose").get_attribute("aria-label")
