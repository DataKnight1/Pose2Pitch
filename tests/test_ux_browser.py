"""Insight-first UI (ux_v2, docs/user-guide.md) in Chromium, without Node or competition data.

The API is served from a SYNTHETIC UI FIXTURE: the official-format test fixture
(tests/fixtures/skillcorner_like.py) is processed by the real pipeline and the real
endpoints build the payloads, which page.route then serves to the static frontend.
"""

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_episodes import M, store  # noqa: F401  (fixture store + synthetic engagement)
from test_pose_viewer import browser, static_url  # noqa: F401


# --------------------------------------------------------------------------- pure modules


def test_name_check_respects_native_disclosure_visibility(module_page):
    """Closed details must not produce false unnamed controls; opening them must expose real omissions."""
    from scripts.checks.verify_ux import unnamed_controls

    module_page.set_content("""<details><summary>More evidence</summary>
      <a href="#evidence">Open evidence</a><button id="unnamedHidden"></button></details>
      <button id="unnamedVisible"></button><button aria-label="Play"></button>""")
    assert unnamed_controls(module_page) == ["unnamedVisible"]
    module_page.locator("summary").click()
    assert unnamed_controls(module_page) == ["unnamedHidden", "unnamedVisible"]


@pytest.fixture
def module_page(browser, static_url):
    """Browser page on an empty document, for importing ES modules directly."""
    page = browser.new_page()
    page.route("**/ux-test", lambda route: route.fulfill(body="<main></main>", content_type="text/html"))
    page.goto(static_url + "/ux-test")
    yield page
    page.close()


def test_routes_are_parsed_strictly(module_page):
    r = module_page.evaluate("""async () => {
      const {parseRoute, studioHash} = await import('/js/router.js');
      return {
        empty: parseRoute(''), insights: parseRoute('#/insights').view,
        studio: parseRoute('#/studio/1925299/9_757/compare'), badStep: parseRoute('#/studio/1925299/9_757/nope').step,
        badMatch: parseRoute('#/studio/abc').matchId,
        lab: parseRoute('#/lab/replay?match=1925299&clock=4980600&player=11897&from=1925299%2F9_757&at=77%3A37.4%202H'),
        labDefault: parseRoute('#/lab/unknown').section, labBad: parseRoute('#/lab/models?match=1;drop&clock=x').params,
        hash: studioHash(1, 'a b', 'explain'),
        moment: studioHash(1, 'a b', 'compare', 120.3), malformed: parseRoute('#/studio/1/%z').episodeId,
      };
    }""")
    assert r["empty"]["view"] == "insights" and r["insights"] == "insights"
    assert r["studio"] == {"view": "studio", "matchId": 1925299, "episodeId": "9_757", "step": "compare", "params": {}}
    assert r["badStep"] is None and r["badMatch"] is None
    assert r["lab"]["section"] == "replay"
    assert r["lab"]["params"] == {
        "match": 1925299,
        "clock": 4980600,
        "player": 11897,
        "from": "1925299/9_757",
        "at": "77:37.4 2H",
    }
    assert r["labDefault"] == "replay" and r["labBad"]["match"] is None and r["labBad"]["clock"] is None
    assert r["hash"] == "#/studio/1/a%20b/explain"
    assert r["moment"] == "#/studio/1/a%20b/compare?t=120" and r["malformed"] == "%z"


def test_display_blending_never_crosses_gaps_or_invents_states(module_page):
    r = module_page.evaluate("""async () => {
      const m = await import('/js/studio-pitch.js');
      const frames = [
        {t: 0, players: [[1, 0, 0, true], [2, 10, 0, true]], ball: {x: 0, y: 0, z: 0}},
        {t: 100, players: [[1, 1, 0, true]], ball: {x: 1, y: 0, z: 0}},          // player 2 missing here
        {t: 500, players: [[1, 5, 0, false], [2, 12, 0, true]], ball: null},      // 400 ms gap
      ];
      const at = t => Object.fromEntries([...m.positionsAt(frames, t)]
          .map(([k, v]) => [k, [+v.x.toFixed(3), v.detected]]));
      const focal = [
        {t: 0, reach_xy: [{horizon_s: 1, centre: [0, 0], radius_m: 1}],
            reach_pose: {horizon_s: 1, boundary: [[1, 0]]}, facing: {torso_deg: 170}},
        {t: 100, reach_xy: [{horizon_s: 1, centre: [1, 0], radius_m: 2}], reach_pose: null, facing: {torso_deg: -170}},
        {t: 200, reach_xy: null, reach_pose: null, facing: {torso_deg: null}},
      ];
      const f50 = m.focalAt(focal, 50), f150 = m.focalAt(focal, 150);
      return {
        floor: [m.floorIndex(frames, -1), m.floorIndex(frames, 0), m.floorIndex(frames, 99), m.floorIndex(frames, 501)],
        mid: at(50), held: at(300), late: at(500), before: at(-10),
        ball: [m.ballAt(frames, 50)?.x, m.ballAt(frames, 300)?.x, m.ballAt(frames, 500)],
        f50: {r: f50.reach_xy[0].radius_m, pose: f50.reach_pose, facing: f50.facing.torso_deg},
        f150: {xy: f150.reach_xy && f150.reach_xy[0].radius_m, pose: f150.reach_pose, facing: f150.facing.torso_deg},
        none: m.focalAt(focal, -5),
        full: m.episodeBounds(null, 'full'),
        colour: [m.colourFor('#ff8000', .5), m.colourFor('nonsense', 1)],
      };
    }""")
    assert r["floor"] == [-1, 0, 0, 2]
    assert r["mid"] == {"1": [0.5, True], "2": [10.0, True]}  # 2 is absent at t=100: held, not moved
    assert r["held"] == {"1": [1.0, True]}  # inside a 400 ms gap: last frame, no blend
    assert r["late"] == {"1": [5.0, False], "2": [12.0, True]}
    assert r["before"] == {}
    assert r["ball"] == [0.5, 1, None]
    # XY blends (both frames have it); the pose boundary is frame 0's own (next frame has none): held, not blended.
    assert r["f50"]["r"] == 1.5 and r["f50"]["pose"] == {"horizon_s": 1, "boundary": [[1, 0]]}
    assert abs(r["f50"]["facing"]) == 180  # shortest arc 170 -> -170
    assert r["f150"]["xy"] == 2 and r["f150"]["pose"] is None and r["f150"]["facing"] == -170
    assert r["none"] is None
    assert r["full"] == {"x0": -56.5, "x1": 56.5, "y0": -38, "y1": 38}
    assert r["colour"] == ["rgba(255,128,0,0.5)", "rgba(159,179,192,1)"]


def test_pose_band_charts_and_filters(module_page):
    r = module_page.evaluate("""async () => {
      const s = await import('/js/studio.js');
      const c = await import('/js/studio-chart.js');
      const f = (t, deg) => ({t, facing: {torso_deg: deg}});
      const focal = [f(0, 10), f(100, 12), f(200, null), f(300, 5), f(700, 6)];
      const items = [
        {episode_id: 'a', pose: {status: 'inspectable'}, outcome: {lead_to_shot: false},
            defender: {short_name: 'X. Def'}, carrier: {short_name: 'Y'}},
        {episode_id: 'b', pose: {status: 'unavailable'}, outcome: {lead_to_shot: true},
            defender: {short_name: 'Z'}, carrier: {short_name: 'Y'}},
      ];
      return {
        band: s.poseBandGradient(focal, 0, 1000), none: s.poseBandGradient([f(0, null)], 0, 1000),
        segs: c.segments([{t: 0, v: 1}, {t: 100, v: null}, {t: 200, v: 2}, {t: 300, v: 3}, {t: 900, v: 4}], 'v'),
        pose: s.filterEpisodes(items, 'pose').map(e => e.episode_id),
            shot: s.filterEpisodes(items, 'shot').map(e => e.episode_id),
        search: s.filterEpisodes(items, 'all', 'def').map(e => e.episode_id),
        defaults: [s.defaultFilter(items), s.defaultFilter([items[1]]), s.defaultFilter([])],
        clock: [s.clockLabel(4657400), s.clockLabel(null)],
        headline: s.episodeHeadline({subtype: 'recovery_press', defender: {short_name: 'A'},
            carrier: {short_name: 'B'}, clock: '01:02.3', period_label: '2H'}),
      };
    }""")
    # Three runs: [0, 100], [300] and [700] (the 400 ms gap breaks the run).
    assert r["band"].count("rgba(195,155,255,.55)") == 6 and "transparent 20.00%" in r["band"]
    assert r["none"] == "none"
    assert r["segs"] == [[[0, 1]], [[200, 2], [300, 3]], [[900, 4]]]
    assert r["pose"] == ["a"] and r["shot"] == ["b"] and r["search"] == ["a"]
    assert r["defaults"] == ["pose", "shot", "all"]
    assert r["clock"] == ["77:37.4", "--:--"]
    assert r["headline"] == "A recovery-presses B · 01:02.3 2H"


# --------------------------------------------------------------------------- full shell


def _synthetic_reach_card(root: Path) -> dict:
    """The reach result card built by `insights.reach_card` from a synthetic, clean evidence record under `root`."""
    from pose2pitch.match import insights

    folder = root / "outputs" / "experiments" / insights.XY_EXPERIMENT
    folder.mkdir(parents=True)
    run = {
        "status": "completed",
        "dirty_worktree": False,
        "experiment_id": insights.XY_EXPERIMENT,
        "git_commit": "0" * 40,
    }
    horizon = {
        "R_coverage": {"value": 0.951, "ci95": [0.94, 0.96]},
        "M2": {"median": 0.9, "n": 1000},
        "M0": {"median": 2.1},
        "by_speed_band": {"5-99": {"R_coverage": 0.9}},
    }
    folds = [{"held_out_match": match, "by_horizon": {"1000": horizon}} for match in (1925299, 1996435)]
    (folder / "run.json").write_text(json.dumps(run), encoding="utf-8")
    (folder / "metrics.json").write_text(json.dumps({"folds": folds}), encoding="utf-8")
    card = insights.reach_card(root)
    assert card is not None
    return card


@pytest.fixture
def api_payloads(store, tmp_path_factory):  # noqa: F811
    """Real API responses on the fixture store, served to the frontend by `open_app`.

    Experiment records are generated into the gitignored outputs/ folder, so the reach result card is built from a
    synthetic evidence record when the repository has none; the Findings page then always shows a result chapter.
    """
    from pose2pitch.api.server import app

    client = TestClient(app)
    insights_body = client.get("/api/insights").json()
    if not any((c.get("chart") or {}).get("kind") == "coverage" for c in insights_body["cards"]):
        insights_body["cards"].insert(1, _synthetic_reach_card(tmp_path_factory.mktemp("records")))
    episode = client.get(f"/api/matches/{M}/episodes/9_1").json()
    listing = client.get(f"/api/matches/{M}/episodes").json()
    second = copy.deepcopy(episode)
    second["episode_id"] = second["event_id"] = "9_2"
    listing_two = copy.deepcopy(listing)
    clone = copy.deepcopy(next(e for e in listing["episodes"] if e["episode_id"] == "9_1"))
    clone["episode_id"] = clone["event_id"] = "9_2"
    clone["anchor_clock_ms"] += 100
    listing_two["episodes"].append(clone)
    return {
        "/api/insights": insights_body,
        "/api/matches": client.get("/api/matches").json(),
        f"/api/matches/{M}/meta": client.get(f"/api/matches/{M}/meta").json(),
        f"/api/matches/{M}/segment": client.get(
            f"/api/matches/{M}/segment", params={"start_ms": 0, "duration_ms": 10000, "timebase": "playback"}
        ).json(),
        f"/api/matches/{M}/events": client.get(f"/api/matches/{M}/events").json(),
        f"/api/matches/{M}/episodes": listing_two,
        f"/api/matches/{M}/episodes/9_1": episode,
        f"/api/matches/{M}/episodes/9_2": second,
        f"/api/matches/{M}/episodes/9_1/pose": client.get(
            f"/api/matches/{M}/episodes/9_1/pose", params={"player_id": 101}
        ).json(),
        "/api/provenance": client.get("/api/provenance").json(),
        f"/api/matches/{M}/report": client.get(f"/api/matches/{M}/report").json(),
    }


def open_app(browser, static_url, payloads, hash_, width=1440, height=900, reduced=False, delays=None, fail=()):  # noqa: F811
    """Open the app at `hash_` with the API served from `payloads` (optional delays and failures)."""
    page = browser.new_page(viewport={"width": width, "height": height})
    if reduced:
        page.emulate_media(reduced_motion="reduce")
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    pending = []

    def handle(route):
        """Serve a captured payload, a delayed one or a 503, by request path."""
        path = route.request.url.split("://", 1)[1].split("/", 1)[1].split("?")[0]
        path = "/" + path
        if path in fail:
            return route.fulfill(
                status=503,
                content_type="application/json",
                body=json.dumps({"detail": "Store offline (test)", "error": {"code": "MATCH_NOT_PROCESSED"}}),
            )
        if path not in payloads:
            return route.fulfill(
                status=404, content_type="application/json", body=json.dumps({"detail": f"no fixture for {path}"})
            )
        body = json.dumps(payloads[path])
        if delays and path in delays:
            pending.append((route, body))
            return None
        return route.fulfill(status=200, content_type="application/json", body=body)

    page.route("**/api/**", handle)
    page.release = lambda: [r.fulfill(status=200, content_type="application/json", body=b) for r, b in pending]
    page.goto(f"{static_url}/index.html{hash_}")
    return page


def test_insights_lead_with_the_question_and_link_to_episodes(browser, static_url, api_payloads):  # noqa: F811
    """Lead with the recorded engagement result and keep earlier findings available."""
    api_payloads["/api/insights"]["engagement_study"] = {
        "status": "exploratory",
        "folds": [{"match_id": M, "n": 12, "delta_m": 0.012, "ci95_m": [-0.004, 0.019]}],
        "consistent_improvement": False,
    }
    page = open_app(browser, static_url, api_payloads, "#/findings")
    page.wait_for_selector(".card-feature")
    assert page.title() == "Findings · Pose2Pitch"
    assert page.locator(".p2p-nav a[aria-current=page]").text_content().strip() == "Models & evidence"
    first_finding = page.locator(".card-feature").first
    assert first_finding.get_attribute("data-engagement-study") == ""
    assert "one-second displacement" in first_finding.inner_text()
    assert "+12.0 mm" in first_finding.inner_text()
    page.get_by_text("Earlier pose and tracking studies", exact=True).click()
    first = page.locator("[data-card]").first
    assert first.get_attribute("data-card") == "pose-vs-xy"
    assert "PRE-REGISTERED" in first.inner_text().upper()
    caption = page.locator("[data-pose-caption]").inner_text()  # sample-only store: inspection wording
    assert "only processed pose window" in caption and "none meets the pre-declared case-study gate" in caption
    href = page.locator('[data-card^="episode-"] a.btn-primary').first.get_attribute("href")
    assert href == f"#/studio/{M}/9_1"
    page.locator('[data-card^="episode-"] a.btn-primary').first.click()
    page.wait_for_selector(".sentences")
    assert page.locator("#studioCanvas").get_attribute("data-episode") == "9_1"
    assert page.errors == []
    page.close()


def test_studio_steps_keyboard_and_honest_states(browser, static_url, api_payloads):  # noqa: F811
    page = open_app(browser, static_url, api_payloads, f"#/studio/{M}/9_1")
    page.wait_for_selector(".sentences")
    page.locator(".skip-link").press("Enter")
    assert page.evaluate("document.activeElement.id") == "main"
    assert page.evaluate("location.hash") == f"#/studio/{M}/9_1"
    assert page.locator("#tab-observe").get_attribute("aria-selected") == "true"
    # A duel with measured pose shows no status chip; the question is stated in plain words.
    assert page.locator("#episodeStatus").inner_text() == ""
    assert page.locator("#duelGoal").inner_text().startswith("Could ")
    assert page.locator("#stepper [role=tab]").count() == 3
    page.locator("#nextStep").click()
    assert page.locator("#tab-compare").get_attribute("aria-selected") == "true"
    assert page.evaluate("location.hash") == f"#/studio/{M}/9_1/compare"
    page.locator("body").press("1")
    assert page.locator("#tab-observe").get_attribute("aria-selected") == "true"
    page.locator("body").press("2")
    page.wait_for_selector("#liveCompare .metric")
    body = page.locator("#storyBody").inner_text()
    assert "Inspection only" not in body and "not evidence that pose improves prediction" in body
    assert page.locator("#studioCanvas").get_attribute("data-step") == "compare"
    before = page.locator("#studioCanvas").get_attribute("data-time")
    page.locator("#studioTimeline").focus()
    page.keyboard.press("Shift+ArrowRight")
    page.wait_for_timeout(100)
    assert int(page.locator("#studioCanvas").get_attribute("data-time")) > int(before)
    page.locator("#stepper [aria-selected=true]").focus()
    page.keyboard.press("End")
    assert page.locator("#tab-evidence").get_attribute("aria-selected") == "true"
    assert "case_rule_v1" in page.locator("#storyBody").inner_text()
    page.locator("[data-action=pose]").click()
    page.wait_for_function(
        (
            "document.querySelector('#poseNote').textContent.includes('P101') || "
            "document.querySelector('#poseNote').textContent.includes('No measured pose')"
        )
    )
    page.keyboard.press("Escape")
    lab = page.locator("[data-lab-link=replay]").get_attribute("href")
    assert lab.startswith(f"#/lab/replay?match={M}&clock=") and "player=101" in lab
    assert page.errors == []
    page.close()
    # Older five-step links open the part that now holds the step.
    page = open_app(browser, static_url, api_payloads, f"#/studio/{M}/9_1/understand")
    page.wait_for_selector(".sentences")
    assert page.locator("#tab-observe").get_attribute("aria-selected") == "true"
    page.close()


def test_reduced_motion_does_not_autoplay(browser, static_url, api_payloads):  # noqa: F811
    page = open_app(browser, static_url, api_payloads, f"#/studio/{M}/9_1", reduced=True)
    page.wait_for_selector(".sentences")
    page.wait_for_timeout(600)
    assert page.locator("#studioPlay").get_attribute("data-playing") == "false"
    anchor = api_payloads[f"/api/matches/{M}/episodes/9_1"]["anchor_timestamp_ms"]
    assert int(page.locator("#studioCanvas").get_attribute("data-time")) == anchor
    assert page.locator("#motionToggle").get_attribute("aria-pressed") == "true"
    page.close()


def test_late_responses_never_replace_the_current_episode(browser, static_url, api_payloads):  # noqa: F811
    page = open_app(browser, static_url, api_payloads, "#/insights", delays={f"/api/matches/{M}/episodes/9_1"})
    page.evaluate(f"location.hash = '#/studio/{M}/9_1'")
    page.wait_for_selector("#stageMessage")
    assert page.locator("#stageMessage").is_visible()  # loading, overlays cleared
    assert page.locator("#studioCanvas").get_attribute("data-episode") == ""
    page.evaluate(f"location.hash = '#/studio/{M}/9_2'")
    page.wait_for_selector(".sentences")
    assert page.locator("#studioCanvas").get_attribute("data-episode") == "9_2"
    page.release()  # the stale 9_1 response arrives last
    page.wait_for_timeout(400)
    assert page.locator("#studioCanvas").get_attribute("data-episode") == "9_2"
    assert page.evaluate("location.hash").startswith(f"#/studio/{M}/9_2")
    page.close()


def test_errors_are_explained_with_retry(browser, static_url, api_payloads):  # noqa: F811
    page = open_app(browser, static_url, api_payloads, f"#/studio/{M}/9_1", fail=(f"/api/matches/{M}/episodes/9_1",))
    page.wait_for_selector("#stageRetry")
    assert "Store offline (test)" in page.locator("#stageMessage").inner_text()
    assert page.locator("#studioPlay").is_disabled()
    page.close()
    page = open_app(browser, static_url, api_payloads, "#/findings", fail=("/api/insights",))
    page.wait_for_selector("#insightsRetry")
    assert "Store offline (test)" in page.locator("#insightsStatus").inner_text()
    assert "Unavailable" in page.locator("#heroFacts").inner_text()
    page.close()


@pytest.mark.parametrize("width,height", [(1920, 1080), (1440, 900), (1024, 768), (768, 1024), (390, 844), (375, 812)])
def test_layouts_fit_without_horizontal_scroll(browser, static_url, api_payloads, width, height):  # noqa: F811
    for hash_, ready in (
        ("#/findings", ".card-feature"),
        (f"#/studio/{M}/9_1/compare", "#liveCompare .metric"),
        ("#/lab/models", ".data-table"),
    ):
        page = open_app(browser, static_url, api_payloads, hash_, width, height, reduced=True)
        page.wait_for_selector(ready)
        assert page.evaluate("document.documentElement.scrollWidth") <= width, (hash_, width)
        if "studio" in hash_:
            box = page.locator("#studioCanvas").bounding_box()
            assert box["height"] >= 250 and box["width"] >= min(width - 40, 700)  # the pitch is never a thumbnail
            if width == 375:
                page.locator("#nextStep").click()
                assert page.locator("#tab-evidence").get_attribute("aria-selected") == "true"
                assert 64 <= page.locator("#stepper").bounding_box()["y"] < height / 2
        assert page.errors == []
        page.close()


def test_pose_caption_states_case_studies_with_full_pose(browser, static_url, api_payloads):  # noqa: F811
    """insight_rule_v2: with full pose and eligible cases, the caption must not claim that none is eligible."""
    import copy

    payloads = copy.deepcopy(api_payloads)
    body = payloads["/api/insights"]
    body["pose_status"] = {str(M): "full"}
    for card in body["cards"]:
        if card["kind"] == "pose_episode":
            card["status"] = "experimental"
    page = open_app(browser, static_url, payloads, "#/findings")
    page.wait_for_selector("[data-pose-caption]")
    caption = page.locator("[data-pose-caption]").inner_text()
    assert "Representative case studies" in caption and "case_rule_v1" in caption
    assert "none meets" not in caption and "only processed pose window" not in caption
    assert page.errors == []
    page.close()


def test_shared_moment_and_lab_return_restore_the_same_step_and_time(browser, static_url, api_payloads):  # noqa: F811
    """The playhead stays explicit in shared links and across the Lab navigation."""
    page = open_app(browser, static_url, api_payloads, f"#/studio/{M}/9_1/compare", reduced=True)
    page.get_by_role("button", name="Engagement starts").click()
    page.locator("#studioForward").click()
    playhead = page.locator("#studioTimeline").get_attribute("aria-valuenow")
    href = f"#/studio/{M}/9_1/compare?t={playhead}"
    page.locator("#shareMoment").click()
    assert page.locator("#momentLink").input_value().endswith(href)
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.locator("#copyMoment").click()
    page.wait_for_function("document.querySelector('#shareStatus').textContent === 'Link copied.'")
    assert page.evaluate("navigator.clipboard.readText()").endswith(href)
    page.keyboard.press("Escape")
    fresh = open_app(browser, static_url, api_payloads, href)
    fresh.wait_for_selector("#liveCompare .metric")
    assert fresh.locator("#studioTimeline").get_attribute("aria-valuenow") == playhead
    assert fresh.locator("#studioPlay").get_attribute("data-playing") == "false"
    assert fresh.errors == []
    fresh.close()
    lab_url = page.locator("#openMomentInLab").get_attribute("href")
    page.evaluate("url => { location.hash = url.replace('/replay?', '/models?'); }", lab_url)
    page.wait_for_selector("#labContext a")
    assert page.locator("#labContext a").get_attribute("href") == href
    assert f"t={playhead}" in page.locator('#researchTabs a[data-tab="lab/demand"]').get_attribute("href")
    page.locator("#labContext a").click()
    page.wait_for_selector("#liveCompare .metric")
    assert page.locator("#studioTimeline").get_attribute("aria-valuenow") == playhead
    assert page.errors == []
    page.close()


def test_native_tracking_and_events_keep_the_episode_context(browser, static_url, api_payloads):  # noqa: F811
    """An old Studio link resolves to the native Tracking page and survives event inspection."""
    context = f"match={M}&clock=1200&player=101&from={M}%2F9_1&at=00%3A01.2+1H&t=1200&step=observe"
    page = open_app(browser, static_url, api_payloads, f"#/lab/readers?{context}", width=375, height=812, reduced=True)
    page.wait_for_selector("#trackingDetails tbody tr")
    assert page.locator("#labTitle").inner_text() == "Tracking data"
    assert page.locator("iframe").count() == 0
    assert page.locator("#dataPlayer").input_value() == "101"
    assert page.locator("#dataFrameTime").inner_text() == "00:01.2 · P1"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return_link = page.locator("#labContext a").get_attribute("href")
    page.get_by_role("link", name="Events near this frame").click()
    page.wait_for_selector("#eventRows [data-event-index]")
    assert page.locator("#dataNear").is_checked()
    assert page.locator("#labTitle").inner_text() == "Match events"
    page.locator("#eventDetails summary").click()
    assert page.locator("#eventDetails details[open]").is_visible()
    assert page.locator("#labContext a").get_attribute("href") == return_link
    page.get_by_role("link", name="Inspect tracking sample").click()
    page.wait_for_selector("#trackingDetails tbody tr")
    assert page.locator("#labContext a").get_attribute("href") == return_link
    assert page.errors == []
    page.close()


def test_episode_browser_pages_and_ignores_stale_match_responses(browser, static_url, api_payloads):  # noqa: F811
    """Every result can be browsed, and a delayed match cannot overwrite the current filter results."""
    payloads = copy.deepcopy(api_payloads)
    first_path = f"/api/matches/{M}/episodes"
    other = 1996435
    other_path = f"/api/matches/{other}/episodes"
    payloads[other_path] = copy.deepcopy(payloads[first_path])
    payloads[other_path]["episodes"] = []
    payloads["/api/matches"].append({**payloads["/api/matches"][0], "match_id": other, "home_team_name": "Fixture"})
    seed = payloads[first_path]["episodes"][0]
    payloads[first_path]["episodes"] = [{**seed, "episode_id": f"9_{i}"} for i in range(1, 32)]
    page = open_app(browser, static_url, payloads, f"#/studio/{M}/9_1", reduced=True, delays={other_path})
    page.locator("#episodePickerButton").click()
    page.wait_for_selector("#pickerList [aria-current=true]")
    assert page.locator("#pickerList li").count() == 30
    page.locator("#pickerNext").click()
    page.wait_for_selector('#pickerList [data-episode="9_31"]')
    assert page.locator("#pickerList li").count() == 1
    page.locator("#pickerMatch").select_option(str(other))
    page.wait_for_function("document.querySelector('#pickerCount').textContent.includes('Loading episodes')")
    page.locator("#pickerMatch").select_option(str(M))
    page.wait_for_selector('#pickerList [data-episode="9_1"]')
    page.release()
    page.wait_for_timeout(100)
    assert page.locator('#pickerList [data-episode="9_1"]').is_visible()
    page.locator("#pickerSearch").fill("No matching player")
    page.wait_for_function("document.querySelector('#pickerCount').textContent.includes('No episodes match')")
    page.locator("#pickerSearch").clear()
    page.wait_for_selector('#pickerList [data-episode="9_1"]')
    assert page.errors == []
    page.close()


def test_mobile_menu_keeps_focus_and_opens_research(browser, static_url, api_payloads):  # noqa: F811
    """Native modal navigation supports Escape, restores focus and offers Home, Match and Research."""
    page = open_app(browser, static_url, api_payloads, "#/findings", width=390, height=844, reduced=True)
    page.wait_for_selector(".card-feature")
    toggle = page.locator("#menuToggle")
    toggle.click()
    assert toggle.get_attribute("aria-expanded") == "true"
    assert page.evaluate("document.activeElement.closest('dialog').id") == "mobileMenu"
    page.keyboard.press("Escape")
    assert toggle.get_attribute("aria-expanded") == "false"
    assert page.evaluate("document.activeElement.id") == "menuToggle"
    toggle.click()
    routes = page.locator("#mobileMenu nav a, #mobileMenu a[data-route]").evaluate_all(
        "els => els.map(a => a.dataset.route)"
    )
    assert [r for r in routes if r] == ["arena", "pose", "twin", "demand", "models", "source"]
    page.locator('#mobileMenu a[data-route="twin"]').click()
    page.wait_for_selector("#researchTabs:not([hidden])")
    assert not page.locator("#mobileMenu").is_visible()
    assert page.errors == []
    page.close()


def test_editorial_chapters_use_supplied_values_and_preserve_all_findings(browser, static_url, api_payloads):  # noqa: F811
    """Display numbers must follow the actual payload; every curated card remains reachable after regrouping."""
    payloads = copy.deepcopy(api_payloads)
    result = next(c for c in payloads["/api/insights"]["cards"] if (c.get("chart") or {}).get("kind") == "coverage")
    result["chart"]["series"][0]["value"] = 0.1234  # deliberately distinctive synthetic display value
    extra = copy.deepcopy(next(c for c in payloads["/api/insights"]["cards"] if c["kind"].endswith("episode")))
    extra["id"] += "-additional-ui-fixture"
    payloads["/api/insights"]["cards"].append(extra)
    page = open_app(browser, static_url, payloads, "#/findings", reduced=True)
    page.wait_for_selector(".card-feature")
    assert page.locator(".chapter").count() == 3
    assert page.locator(".finding-number strong").first.inner_text() == "12.34%"
    expected = {c["id"] for c in payloads["/api/insights"]["cards"]}
    actual = set(page.locator("[data-card]").evaluate_all("els=>els.map(el=>el.dataset.card)"))
    assert actual == expected
    page.locator(".episode-library > summary").click()
    preview = page.locator(".episode-list canvas").first
    assert preview.evaluate("el=>el.width > 0 && el.height > 0")
    assert page.errors == []
    page.close()


def test_coach_story_respects_the_order_of_play_and_missing_evidence(module_page):
    """The selected comparison precedes release. No regain, reception or scan is inferred from a failed pass."""
    result = module_page.evaluate("""async () => {
      const {coachStory, comparisonSample} = await import('/js/coach-story.js');
      const b = {actors: {defender: {last_name: 'Green', team_id: 1}, carrier: {player_id: 3, last_name: 'Blue'}},
        anchor_timestamp_ms: 100, key_moments: {pass: {player_id: 4, end_t: 90}, reception: 110},
        players: {4: {short_name: 'A. Grey'}, 5: {team_id: 1, short_name: 'J. White'}},
        events: [{player_id: 4, targeted_id: 3, end_t: 90, end_type: 'pass', pass_outcome: 'successful'},
          {event_id: 'p', end_type: 'pass', pass_outcome: 'unsuccessful'}],
        next_action: {carrier_possession: {event_id: 'p', end_type: 'pass', end_t: 120}},
        summary: {anchor: {t: 100}}, focal: [{t: 130, t_pose_s: 2, t_xy_s: 1}]};
      const first = coachStory(b), at = comparisonSample(b).t;
      b.next_action.next_possession = {player_id: 5};
      b.events[0].pass_outcome = 'unsuccessful';
      const covered = coachStory(b, {cover_point: [1, 2]});
      return {first, at, next: coachStory(b), covered, gap: coachStory(b, null)};
    }""")
    assert result["at"] == 100
    assert "before Blue received the pass from Grey" in result["first"]["play"]
    assert "won the ball back" not in result["first"]["result"]
    assert "unavailable" in result["first"]["scan"]
    assert "received" not in result["next"]["play"]
    assert "White won the ball back" in result["next"]["result"]
    assert "diamond" in result["covered"]["cover"]
    assert "no cover point" in result["gap"]["cover"]
