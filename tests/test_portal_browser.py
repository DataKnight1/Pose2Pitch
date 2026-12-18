"""Exercise the actual standalone HTML and project-scoped offline worker using synthetic data only."""

import base64
import functools
import gzip
import json
import re
import shutil
import struct
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts.portal.build_portal import build
from test_pose_viewer import browser  # noqa: F401


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """Build in an isolated folder and derive a test-only local file from the synthetic records."""
    root = tmp_path_factory.mktemp("site")
    public = root / "Pose2Pitch"
    build(public)
    html = (public / "index.html").read_text(encoding="utf-8")
    demo = base64.b64decode(re.search(r'id="samplePackage">([^<]+)', html)[1])
    size = int.from_bytes(demo[-12:-8], "little")
    index = json.loads(demo[-12 - size : -12])
    assert index["kind"] == "demo"
    assert index["match_id"] == 910001

    def record(key):
        """Inspect the actual embedded bytes before testing file playback."""
        start, length, *_ = index["records"][key]
        return json.loads(gzip.decompress(demo[start : start + length]))

    meta = record("meta")
    assert meta["source_kind"] == "simulation"
    assert {row["player_id"] for row in meta["players"]} == {
        team * 100 + shirt for team in (901, 902) for shirt in range(1, 12)
    }
    assert len(record("episodes")["episodes"]) == 6
    assert len(record("passes")["passes"]) == 6
    assert len(record("snapshots")) == 12
    assert all(record(f"twin/{i}")["status"] == "available" for i in range(12))
    assert record("threat-surface")["status"] == "available"
    index["kind"] = "private"
    directory = json.dumps(index).encode()
    package = root / "test.p2p"
    package.write_bytes(demo[: -12 - size] + directory + struct.pack("<I", len(directory)) + b"P2PINDEX")
    assert set(p.name for p in public.iterdir()) == {"index.html", "licenses.txt", "sw.js"}
    assert "/assets/teams/" not in html and "connect-src 'none'" in html
    return public, package


def test_private_replay_from_disk_with_no_network(browser, site):
    """Read two halves, a pose slice, a saved snapshot, a missing time and an invalid file."""
    public, package = site
    page = browser.new_page(reduced_motion="reduce", viewport={"width": 390, "height": 844})
    errors, requests = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: requests.append(r.url) if r.url.startswith("http") else None)
    page.goto((public / "index.html").as_uri())
    page.set_input_files(
        "#packageFile", {"name": "invalid.p2p", "mimeType": "application/octet-stream", "buffer": b"bad"}
    )
    page.get_by_text("valid Pose2Pitch").wait_for()
    bad = bytearray(package.read_bytes())
    bad[22] ^= 1
    page.set_input_files(
        "#packageFile", {"name": "changed.p2p", "mimeType": "application/octet-stream", "buffer": bytes(bad)}
    )
    page.get_by_text("integrity check").wait_for()
    page.set_input_files("#packageFile", package)
    page.wait_for_selector("#arenaStage[data-sample]")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    result = page.evaluate("""async () => {
      const load = suffix => window.posePackage.request('/api/matches/910001/' + suffix);
      const data = await load('segment?start_ms=0&duration_ms=24200&include_pose=true');
      const boards = await load('episodes');
      const eid = boards.episodes.find(e=>e.period === 2).episode_id;
      const pose = await load('episodes/'+eid+'/pose?player_id=90208');
      const rows = await load('events?period=2&limit=2');
      const saved = await load('defensive-twin?period=2&timestamp_ms=13200&player_id=90208');
      let missing = false;
      try { await load('defensive-twin?period=1&timestamp_ms=13200&player_id=90208'); }
      catch { missing = true; }
      return [data.frames.length,new Set(data.frames.map(f=>f.clock_ms)).size,
        data.frames.filter(f=>f.timestamp_ms === 11000).map(f=>f.period), saved.period,
        pose.samples.length>0 && pose.samples.every(s=>s.period===2 && s.player_id===90208),
        rows.events.every(e=>e.period===2), missing];
    }""")
    assert result == [242, 242, [1, 2], 2, True, True, True]
    page.click("#libraryAccess")
    page.select_option("#savedActions", "2")
    page.click("#jumpTwin")
    page.wait_for_selector("#twinInspector h2")
    assert page.locator("#twinHorizon").is_disabled()
    assert not errors and not requests
    page.close()


def synthetic_svg(width):
    """Use a simple test rectangle with an identifiable intrinsic size."""
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="12"><rect width="8" height="8"/></svg>'
    return svg.encode()


def test_prepared_club_badges_stay_local(browser, site, tmp_path):
    """The disk build can use a prepared badge. A missing file and the demo use neutral images."""
    public, package = site
    viewer = tmp_path / "portal-dist" / "index.html"
    viewer.parent.mkdir()
    shutil.copyfile(public / "index.html", viewer)
    badge = tmp_path / "web/assets/teams/901/logo.svg"
    badge.parent.mkdir(parents=True)
    badge.write_bytes(synthetic_svg(43))
    page = browser.new_page(reduced_motion="reduce")
    page.context.set_offline(True)
    page.goto(viewer.as_uri())
    page.set_input_files("#packageFile", package)
    page.wait_for_selector("#arenaStage[data-sample]")
    home = page.locator('#arenaMatch img[src^="file:"]')
    home.wait_for()
    assert home.evaluate("async img => {await img.decode(); return img.naturalWidth}") == 43
    page.locator('#arenaMatch img[src^="data:"]').wait_for()
    page.reload()
    page.set_input_files("#badgeFiles", {"name": "902.svg", "mimeType": "image/svg+xml", "buffer": synthetic_svg(49)})
    page.click("#playDemo")
    page.wait_for_selector("#arenaStage[data-sample]")
    assert page.locator('#arenaMatch img[src^="data:"]').count() == 2
    assert page.evaluate("window.posePackage.badges.size") == 0
    page.close()


def test_public_demo_from_pages_scope_offline(browser, site):
    """Cache only the public page, disconnect, reload, enter the demo and read the model register."""
    public, package = site
    urls = []

    class Handler(SimpleHTTPRequestHandler):
        """Collect every access, including those from the service worker."""

        def log_message(self, *_args):
            """Record the path only."""
            urls.append(self.path)

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(public.parent)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    page = browser.new_page(reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.goto(f"http://127.0.0.1:{server.server_port}/Pose2Pitch/")
        page.get_by_text("Available offline", exact=True).wait_for()
        page.context.set_offline(True)
        page.reload()
        page.click("#playDemo")
        page.wait_for_selector("#arenaStage[data-sample]")
        assert page.locator("#libraryAccess").inner_text() == "Simulation"
        assert page.locator("#arenaPlay").get_attribute("data-playing") == "false"
        assert page.locator("#skipApproach").is_hidden()
        assert page.evaluate("document.documentElement.dataset.portalStart") is None
        page.evaluate("location.hash='#/lab/models'")
        page.wait_for_selector("#labModelsContent .study-nav")
        page.goto(f"http://127.0.0.1:{server.server_port}/Pose2Pitch/")
        page.set_input_files(
            "#badgeFiles",
            [
                {"name": "Aster Vale_Logo.svg", "mimeType": "image/svg+xml", "buffer": synthetic_svg(41)},
                {"name": "902.svg", "mimeType": "image/svg+xml", "buffer": synthetic_svg(53)},
            ],
        )
        page.set_input_files("#packageFile", package)
        page.wait_for_selector("#arenaStage[data-sample]")
        badges = page.locator('#arenaMatch img[src^="blob:"]')
        assert badges.evaluate_all(
            "imgs => Promise.all(imgs.map(async img => {await img.decode(); return img.naturalWidth}))"
        ) == [41, 53]
        page.reload()
        page.set_input_files("#packageFile", package)
        page.wait_for_selector("#arenaStage[data-sample]")
        assert page.locator('#arenaMatch img[src^="data:"]').count() == 2
        assert not errors
        assert all(
            path in {"/Pose2Pitch/", "/Pose2Pitch/index.html", "/Pose2Pitch/sw.js", "/favicon.ico"} for path in urls
        )
    finally:
        page.close()
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize("width,skip", [(1100, False), (390, True)])
def test_portal_flight_holds_first_sample(browser, site, width, skip):
    """The library covers loading and fades to a populated, stationary stadium before playback starts."""
    public, _ = site
    page = browser.new_page(reduced_motion="no-preference", viewport={"width": width, "height": 844})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto((public / "index.html").as_uri())
    page.evaluate("""() => {
        window.flight = [];
        const stage = document.querySelector('#arenaStage'), root = document.documentElement;
        function observe() {
          const phase = root.dataset.portalStart;
          flight.push([phase, stage.dataset.sample, scrollY, root.dataset.entering,
            document.querySelector('#library').hidden, document.querySelector('#arenaPlay').dataset.playing]);
          if (phase || !document.querySelector('#library').hidden) requestAnimationFrame(observe);
        }
        requestAnimationFrame(observe);
    }""")
    page.click("#playDemo")
    page.wait_for_selector("html[data-portal-start=flight] #skipApproach")
    if skip:
        page.keyboard.press("Enter")
    page.wait_for_selector("html:not([data-portal-start]) #arenaPlay[data-playing=true]")
    flight = page.evaluate("window.flight")
    assert all(not row[3] and row[2] == 0 for row in flight)
    assert any(row[0] == "loading" and not row[4] for row in flight)
    samples = [row for row in flight if row[0] == "flight"]
    assert samples and {row[1] for row in samples} == {"3200"}
    assert all(row[5] == "false" for row in samples)
    assert page.locator("#library").is_hidden() and page.locator("#skipApproach").is_hidden()
    assert page.locator("#arenaStage").get_attribute("data-docked") == "true"
    assert not errors
    page.close()


def test_portal_without_webgl_skips_3d_flight(browser, site):
    """A browser without WebGL lands on the usable overhead map without a 3D transition."""
    public, _ = site
    page = browser.new_page(reduced_motion="no-preference")
    page.add_init_script("""const context = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function(kind, ...args) {
        return kind.includes('webgl') ? null : context.call(this, kind, ...args);
      };""")
    page.goto((public / "index.html").as_uri())
    page.click("#playDemo")
    page.wait_for_selector("html:not([data-portal-start]) #arenaStage[data-view=map][data-sample]")
    assert page.locator("#skipApproach").is_hidden()
    assert page.locator("#arenaPlay").is_enabled()
    page.close()
