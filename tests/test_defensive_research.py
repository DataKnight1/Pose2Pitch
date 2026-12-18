"""Synthetic checks for the held-out engagement and empirical-readiness models."""

import math
from dataclasses import replace

import numpy as np
import pytest
from test_pose_viewer import browser, static_url  # noqa: F401

from pose2pitch.twin.defensive_research import (
    CORE_FEATURES,
    EMPIRICAL_DRI_VERSION,
    PRIMARY_HORIZON_MS,
    ResearchPolicy,
    engagement_inputs,
    evaluate_engagements,
    predict_empirical_dri,
)


def _samples(effect: float) -> list[dict]:
    """Two distinct matches follow the same planted relationship in independently sampled episodes."""
    rng = np.random.default_rng(10885)
    result = []
    for match in (1, 2):
        for i in range(120):
            f = dict(zip(CORE_FEATURES, rng.normal(size=len(CORE_FEATURES))))
            signal = f["mean_knee_flexion_deg"] * effect
            vx, vy = f["vx_mps"], f["vy_mps"]
            error = rng.normal(0.0, 0.1, size=2)
            result.append(
                {
                    "match_id": match,
                    "period": i % 2 + 1,
                    "timestamp_ms": i * 7_000,
                    "horizon_ms": PRIMARY_HORIZON_MS,
                    "features": f,
                    "displacement": (vx + signal + error[0], vy + error[1]),
                }
            )
    return result


def test_engagement_inputs_transform_xy_with_carrier_bearing() -> None:
    """Yaw and translational projections share the same direction convention."""
    inputs, bearing = engagement_inputs(
        (0.0, 0.0),
        (1.0, -2.0),
        (3.0, 4.0),
        (0.0, 5.0),
        {"head_direction_deg": 0},
        torso_facing_deg=90.0,
        carrier_visual_access=0.4,
    )
    assert bearing == pytest.approx(90.0)
    assert (inputs["vx_mps"], inputs["vy_mps"]) == pytest.approx((-2.0, -1.0))
    assert (inputs["ax_mps2"], inputs["ay_mps2"]) == pytest.approx((4.0, -3.0))
    assert (inputs["torso_cos"], inputs["head_sin"]) == pytest.approx((1.0, -1.0))
    assert inputs["mean_knee_flexion_deg"] is None
    assert (
        engagement_inputs((0, 0), (0, 0), (0, 0), (0, 0), {}, torso_facing_deg=None, carrier_visual_access=None) is None
    )


def test_six_arms_find_planted_posture_gain_with_shared_samples() -> None:
    """Matched comparisons detect a strong pose effect while keeping match folds isolated."""
    rows = _samples(0.8)
    rows[0]["features"]["head_cos"] = None
    model = evaluate_engagements(rows, [1, 2], replace(ResearchPolicy(), bootstrap_samples=30))
    for fold in model["folds"]:
        held = fold["held_out_match"]
        result = fold["horizons"][str(PRIMARY_HORIZON_MS)]
        assert fold["train_matches"] == [3 - held]
        assert result["n_test"] == (119 if held == 1 else 120)
        assert result["status"] == "evaluated"
        assert tuple(result["movement"]) == ("M0", "M1", "M2", "M3", "M4", "M5")
        assert result["movement"]["M2"]["vs_m0_mae_m"]["ci95"][1] < -0.2
        assert fold["horizons"]["300"]["status"] == "unavailable"


def test_noise_only_pose_has_no_large_gain_and_heldout_targets_do_not_change_model() -> None:
    """A held-out outcome mutation cannot change the coefficients used to score that match."""
    rows = _samples(0.0)
    policy = replace(ResearchPolicy(), bootstrap_samples=20)
    baseline = evaluate_engagements(rows, [1, 2], policy)["folds"][0]["horizons"]["1000"]
    mae_d = baseline["movement"]["M2"]["vs_m0_mae_m"]["delta"]
    assert mae_d > -0.025
    for row in rows:
        if row["match_id"] == 1:
            row["displacement"] = (60.0, 60.0)
    changed = evaluate_engagements(rows, [1, 2], policy)["folds"][0]["horizons"]["1000"]
    assert (
        changed["empirical_dri"]["models"]["M3"]["parameters"]
        == baseline["empirical_dri"]["models"]["M3"]["parameters"]
    )
    assert changed["movement"]["M0"]["mae_m"] > baseline["movement"]["M0"]["mae_m"] + 50.0


def test_empirical_readiness_inference_is_directional_and_null_safe() -> None:
    """Serving reproduces stored standardization and refuses missing required posture features."""
    params = {
        "metric_version": EMPIRICAL_DRI_VERSION,
        "features": ["direction_cos", "pelvis_height_m"],
        "mean": [0.0, 1.0],
        "scale": [1.0, 0.5],
        "coef": [1.2, 0.8],
        "intercept": 0.1,
    }
    values = {"pelvis_height_m": 0.5}
    assert predict_empirical_dri(params, values) == pytest.approx(1.0 / (1.0 + math.exp(-0.5)))
    assert predict_empirical_dri(params, values, 180) < predict_empirical_dri(params, values, 0)
    assert predict_empirical_dri(params, {}, 0) is None


def test_research_view_updates_horizon_and_keeps_model_results_accessible(browser, static_url) -> None:
    """The report renders matched movement results and a visible unavailable state on narrow screens."""
    payload = evaluate_engagements(_samples(0.8), [1, 2], replace(ResearchPolicy(), bootstrap_samples=20))
    page = browser.new_page(viewport={"width": 390, "height": 844})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.route(
        "**/research-test",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
            <link rel="stylesheet" href="/css/tokens.css"><link rel="stylesheet" href="/css/twin-research.css">
            <div class="lab-models"><section id="report"></section></div>""",
        ),
    )
    try:
        page.goto(static_url + "/research-test")
        page.evaluate(
            """async payload => {
                const {mountTwinResearch} = await import('/js/twin-research.js');
                mountTwinResearch(document.querySelector('#report'), payload);
            }""",
            payload,
        )
        assert page.get_by_role("heading", name="Does posture improve the prediction?").is_visible()
        assert "120 held-out" in page.locator("[data-study-coverage]").inner_text()
        assert page.get_by_role("rowheader", name="Tracking + posture", exact=True).first.is_visible()
        page.get_by_text("Directional empirical readiness", exact=True).click()
        assert page.get_by_text("Pose-enriched reliability bins", exact=True).is_visible()
        page.get_by_role("combobox", name="Time horizon").select_option("300")
        assert "No paired observations survived" in page.locator("[data-study-body]").inner_text()
        page.get_by_role("combobox", name="Time horizon").select_option("1000")
        page.get_by_role("combobox", name="Held-out match").select_option("1")
        assert page.get_by_role("rowheader", name="Tracking + posture", exact=True).first.is_visible()
        assert not errors
    finally:
        page.close()
