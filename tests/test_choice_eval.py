"""Pose arm of the pass-choice experiment: time join, eligibility, harness validity."""

import json

import duckdb
import numpy as np
import pytest

from pose2pitch.research.choice_eval import (
    attach_carrier_vision,
    evaluate_pose_arm,
    missingness_descriptives,
    nearest_pose,
)


def J(xyz, err=3.0):
    """One joint in SkillCorner's format with uncertainty `err`."""
    return {"xyz": list(xyz), "p90_mae_cm": err}


HEAD_PLUS_X = {
    "nose": J((0.10, 0.0, 1.70)),
    "lEar": J((0.0, 0.08, 1.70)),
    "rEar": J((0.0, -0.08, 1.70)),
    "neck": J((0.0, 0.0, 1.50)),
    "lShoulder": J((0.0, 0.2, 1.45)),
    "rShoulder": J((0.0, -0.2, 1.45)),
    "lHip": J((0.0, 0.1, 1.0)),
    "rHip": J((0.0, -0.1, 1.0)),
}


def store(rows):
    """In-memory store with only `pose_skeletons` rows (period, time, player, joints)."""
    con = duckdb.connect()
    con.execute("""CREATE TABLE pose_skeletons (match_id BIGINT, period INTEGER, timestamp_ms BIGINT, player_id BIGINT,
                   joints_json VARCHAR, source_observation BIGINT)""")
    con.executemany("INSERT INTO pose_skeletons VALUES (?,?,?,?,?,?)", [(*r, i) for i, r in enumerate(rows)])
    return con


def decision(ts=1000, period=1, carrier=7, options=None):
    """A minimal pass decision with two options, the first chosen."""
    options = options or [
        {"receiver_id": 8, "target_xy": [10.0, 0.0], "chosen": True},
        {"receiver_id": 9, "target_xy": [-10.0, 0.0], "chosen": False},
    ]
    return {
        "match_id": 1,
        "period": period,
        "timestamp_ms": ts,
        "carrier": carrier,
        "carrier_xy": (0.0, 0.0),
        "carrier_speed": 0.0,
        "positions": {7: (0.0, 0.0), 8: (10.0, 0.0), 9: (-10.0, 0.0)},
        "options": options,
    }


def test_nearest_pose_respects_period_offset_and_ties():
    con = store(
        [
            (1, 1, 980, 7, "a"),
            (1, 1, 1020, 7, "b"),
            (1, 2, 1000, 7, "other period"),
            (1, 1, 2040, 7, "too far"),
            (1, 1, 3000, 8, "other player"),
        ]
    )
    hits = nearest_pose(con, 1, [decision(1000), decision(2000), decision(3000)])
    assert hits[0]["timestamp_ms"] == 980 and hits[0]["joints_json"] == "a"  # tie at 20 ms -> earlier observation
    assert 1 not in hits and 2 not in hits  # 40 ms away; carrier not observed


def test_measured_observation_wins_over_empty_rows_and_ties_are_deterministic():
    good = json.dumps(HEAD_PLUS_X)
    con = store(
        [
            (1, 1, 980, 7, "null"),
            (1, 1, 1020, 7, good),  # empty row nearer in tie order
            (1, 1, 1980, 7, "{}"),
            (1, 1, 1980, 7, good),  # repeated time key
            (1, 1, 3000, 7, "null"),
        ]
    )  # only an empty row in the window
    hits = nearest_pose(con, 1, [decision(1000), decision(2000), decision(3000)])
    assert hits[0]["timestamp_ms"] == 1020 and hits[0]["joints_json"] == good
    assert hits[1]["joints_json"] == good and hits[1]["source_observation"] == 3
    assert hits[2]["joints_json"] == "null"
    ds = attach_carrier_vision(con, 1, [decision(1000), decision(2000), decision(3000)])
    assert [d["pose"]["status"] for d in ds] == ["eligible", "eligible", "pose_empty"]


def test_eligibility_statuses_and_visual_access_direction():
    con = store(
        [
            (1, 1, 1000, 7, json.dumps(HEAD_PLUS_X)),
            (1, 1, 2000, 7, "{}"),
            (1, 1, 3000, 7, json.dumps({"lHip": J((0, 0.1, 1)), "rHip": J((0, -0.1, 1))})),
        ]
    )
    ds = attach_carrier_vision(con, 1, [decision(1000), decision(2000), decision(3000), decision(4000)])
    assert [d["pose"]["status"] for d in ds] == ["eligible", "pose_empty", "head_unavailable", "no_pose_observation"]
    front, behind = ds[0]["options"]
    assert front["p_visible"] > 0.9 and behind["p_visible"] < 0.05  # head faces +x
    assert front["angle_from_head_deg"] == pytest.approx(0.0, abs=1e-6) and behind[
        "angle_from_head_deg"
    ] == pytest.approx(180.0)
    assert all(o["p_visible"] is None for d in ds[1:] for o in d["options"])  # never imputed


def synthetic(beta_visible, n_per_match=700, n_options=10, seed=3, eligible_share=0.8):
    """Synthetic decisions whose choice depends on visibility with strength `beta_visible` (0 = none)."""
    rng = np.random.default_rng(seed)
    beta_xy = np.array([-0.8, 1.2, -0.3, 0.2, 0, 0.6, 0, 0.4, 0.1, 0.0])
    x, xp, dec, chosen, group, blocks, elig = [], [], [], [], [], [], []
    k = 0
    for match in (1, 2):
        for i in range(n_per_match):
            fx = rng.normal(size=(n_options, 10))
            fx[:, 4] = fx[:, 6] = 0.0
            vis = rng.uniform(size=n_options)
            ang = rng.uniform(0, 1, size=n_options)
            u = fx @ beta_xy + beta_visible * vis
            p = np.exp(u - u.max())
            p /= p.sum()
            c = rng.choice(n_options, p=p)
            x.append(fx)
            xp.append(np.column_stack([vis, ang]))
            dec += [k] * n_options
            chosen += [j == c for j in range(n_options)]
            group += [match] * n_options
            blocks.append(f"{match}:{i % 40}")
            elig.append(rng.uniform() < eligible_share)
            k += 1
    elig = np.array(elig)
    dec = np.array(dec)
    return {
        "x": np.vstack(x),
        "x_pose": np.vstack(xp),
        "decision": dec,
        "chosen": np.array(chosen),
        "group": np.array(group),
        "eligible_decision": elig,
        "eligible": elig[dec],
        "decision_block": np.array(blocks, dtype=object),
    }


def test_harness_detects_a_real_visibility_effect():
    result = evaluate_pose_arm(synthetic(beta_visible=2.0), n_boot=200)
    assert result["criterion_met"] is True
    for fold in result["folds"]:
        assert fold["primary_pose_minus_xy_loglik"][1] > 0
        assert fold["coefficients_standardized"]["XY_pose_nested"]["p_visible"] > 0


def test_harness_manufactures_no_signal_from_noise():
    result = evaluate_pose_arm(synthetic(beta_visible=0.0), n_boot=200)
    assert result["criterion_met"] is False
    assert not all(f["primary_pose_minus_xy_loglik"][1] > 0 for f in result["folds"])
    for fold in result["folds"]:  # calibration and missingness are reported for every model
        assert set(fold["calibration"]) == {"XY_nested", "XY_pose_nested", "XY_established"}
        assert fold["missingness_xy_established"]["ineligible"]["n"] > 0


def test_too_few_eligible_decisions_is_reported_not_evaluated():
    result = evaluate_pose_arm(synthetic(beta_visible=2.0, eligible_share=0.02, n_per_match=200), n_boot=50)
    assert result["criterion_met"] is False
    assert {f["status"] for f in result["folds"]} == {"insufficient_eligible_decisions"}


def test_missingness_descriptives_flag_imbalance():
    def d(status, detected):
        """A minimal decision with the given pose status and carrier detection."""
        return {
            "pose": {"status": status},
            "carrier_detected": detected,
            "carrier_speed": 2.0,
            "pass_outcome": "successful",
            "options": [
                {"chosen": True, "feasible": True, "receiver_detected": True, "distance_m": 10.0, "progression_m": 3.0}
            ],
        }

    out = missingness_descriptives([d("eligible", True)] * 10 + [d("no_pose_observation", False)] * 10)
    assert out["eligible"]["carrier_detected_share"] == 1.0 and out["ineligible"]["carrier_detected_share"] == 0.0
    assert any("carrier_detected_share" in f for f in out["imbalance_flags"])
    failed = {**d("no_pose_observation", True), "pass_outcome": "unsuccessful"}
    out = missingness_descriptives([d("eligible", True)] * 10 + [failed] * 7 + [d("no_pose_observation", True)] * 3)
    assert any(f.startswith("pass_outcome=successful") for f in out["imbalance_flags"])  # 100 % vs 30 %
