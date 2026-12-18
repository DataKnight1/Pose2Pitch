"""Defensive Twin navigation and inspection on a processed synthetic match."""

import re
from urllib.parse import parse_qs, urlparse

import pytest

from pose2pitch.twin.defensive_twin import anatomy_episodes, match_observation, twin_episodes
from pose2pitch.twin.twin_models import analyze_snapshot
from test_defensive_twin import add_anatomy_example, observation_store  # noqa: F401
from test_pose_viewer import browser, static_url  # noqa: F401

MATCH = 1925299
ANCHOR = 2_700_800
DEFENDER = 12
OFF_FRAME = 43


@pytest.fixture
def twin_page(browser, static_url, observation_store):  # noqa: F811
    """Run the real Python snapshot builder for each synthetic browser request."""
    page = browser.new_page(viewport={"width": 1200, "height": 900}, reduced_motion="reduce")
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))

    def handle(route):
        """Serve the application and route analytics through the synthetic DuckDB fixture."""
        url = urlparse(route.request.url)
        if url.path == "/api/matches":
            payload = [{"match_id": MATCH, "home_team_name": "Fixture home", "away_team_name": "Fixture away"}]
        elif url.path == f"/api/matches/{MATCH}/defensive-twin/episodes":
            if parse_qs(url.query).get("anatomy") == ["true"]:
                payload = anatomy_episodes(observation_store, MATCH)
            else:
                payload = twin_episodes(observation_store, MATCH)
        else:
            query = {key: int(float(values[0])) for key, values in parse_qs(url.query).items()}
            base, latest, history = match_observation(
                observation_store,
                MATCH,
                query["period"],
                query["timestamp_ms"],
                query["horizon_ms"],
                query.get("player_id"),
                query.get("target_player_id"),
            )
            payload = analyze_snapshot(base, latest, history, 8.0) if base["status"] == "available" else base
        route.fulfill(json=payload)

    page.route(re.compile(r"/api/matches(?:$|/1925299/defensive-twin)"), handle)
    page.base_url = static_url
    yield page
    page.close()


def test_twin_keyboard_clock_and_data_explorer(twin_page):
    """Use the consistent period clock through pitch, data, and missing-pose samples."""
    from playwright.sync_api import expect

    page = twin_page
    page.goto(f"{page.base_url}/index.html#/twin?match={MATCH}&period=2&t={ANCHOR}&player={DEFENDER}")
    expect(page.locator("#twinStatus")).to_contain_text("measured pose")
    expect(page.locator("#twinClock")).to_have_text("45:00.8 · P2")
    page.locator("#twinLayer").select_option("tracking")
    expect(page.locator("#twinLegend")).to_contain_text("Tracking arrival")
    pitch = page.locator("#twinPitch")
    pitch.focus()
    pitch.press("ArrowRight")
    expect(page.locator("#twinCell")).to_contain_text("Tracking arrival")
    page.locator("#twinHorizon").select_option("500")
    expect(page.locator("#twinView")).not_to_have_attribute("aria-busy", "true")
    assert "horizon=500" in page.url

    page.locator('[data-twin-mode="data"]').click()
    expect(page.locator("#twinTitle")).to_have_text("Data Explorer")
    expect(page.locator("#twinInspector")).to_contain_text("Measured joints and source uncertainty")
    expect(page.get_by_role("rowheader", name="midHip", exact=True)).to_be_visible()
    expect(page.locator("#twinRawTracking")).to_have_attribute("href", re.compile(r"^#/lab/tracking\?match=1925299"))
    page.locator("#twinForward").click()
    expect(page.locator("#twinStatus")).to_contain_text("pose unavailable")
    expect(page.locator("#twinClock")).to_have_text("45:00.9 · P2")
    expect(page.locator("#twinInspector")).to_contain_text("No measured joints")
    assert page.errors == []


def test_twin_untracked_focal_player_recovery(twin_page):
    """An off-frame focal selection is explicit and can be changed without leaving the view."""
    from playwright.sync_api import expect

    page = twin_page
    page.goto(f"{page.base_url}/index.html#/twin?match={MATCH}&period=2&t={ANCHOR}&player={OFF_FRAME}")
    expect(page.locator("#twinStatus")).to_contain_text("player not tracked at frame")
    expect(page.locator("#twinPlayer")).to_have_value(str(OFF_FRAME))
    page.locator("#twinPlayer").select_option(str(DEFENDER))
    expect(page.locator("#twinStatus")).to_contain_text("measured pose")
    expect(page.locator("#twinInspector")).to_contain_text("Defender")
    page.get_by_role("button", name="Anatomy", exact=True).click()
    expect(page.locator("#twinStatus")).to_contain_text("No situations with measured pose and readiness")
    expect(page.locator(".twin-layout")).to_be_hidden()
    assert page.errors == []


def test_anatomy_moves_to_an_eligible_situation_and_filters_the_browser(twin_page, observation_store):  # noqa: F811
    """Enter Anatomy from a missing snapshot and recover the usual list outside it."""
    from playwright.sync_api import expect

    add_anatomy_example(observation_store)
    page = twin_page
    page.goto(f"{page.base_url}/index.html#/twin?match={MATCH}&period=2&t={ANCHOR + 100}&player={DEFENDER}")
    expect(page.locator("#twinStatus")).to_contain_text("pose unavailable")
    page.get_by_role("button", name="Anatomy", exact=True).click()
    expect(page.locator("#twinStatus")).to_contain_text("readiness available")
    expect(page.locator("#twinClock")).to_have_text("45:01.2 · P2")
    expect(page.locator(".twin-big")).not_to_contain_text("Unavailable")
    page.locator("#twinBrowse").click()
    expect(page.locator("#twinEpisodeList button")).to_have_count(1)
    expect(page.locator("#twinEpisodeList button")).to_contain_text("45:01.2 · P2")
    page.locator("#twinEpisodesDialog button", has_text="Close").click()
    page.get_by_role("button", name="Space", exact=True).click()
    page.locator("#twinBrowse").click()
    expect(page.locator("#twinEpisodeList button")).to_have_count(2)
    assert page.errors == []
