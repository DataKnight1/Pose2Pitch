"""Post-match analyst reports and case-study selection (post_match_report_v1).

Claim policy: docs/research.md. Every generated statement has a claim
level (`descriptive`, `comparative_predictive`) and its required context. Causal or
judgemental wording ("wrong", "should", "saw") is never generated. Values are labelled
`observed` (tracking/events), `estimated` (pose-derived) or `model` (reachability).

Inputs: the processed store, its derived tables (docs/architecture.md) and committed experiment
records. Optional UI assets are never read.

Case studies use a pre-declared, deterministic rule (`CaseRule`, case_rule_v1).
* Candidates are Dynamic Events `on_ball_engagement` anchors (the `engagement_start_m3p3`
  event window).
* Eligibility requires all of the following:
  - the carrier is known (`player_in_possession_id`, SOURCE);
  - engager and carrier are both detected at the anchor tracking frame;
  - they are at most `max_distance_m` apart;
  - the engager has a pose observation within ±20 ms of the 10 Hz anchor (explicit
    rate conversion);
  - facing_v2 is resolved with confidence ≥ 80 and worst core-joint p90 ≤ 10 cm;
  - a complete causal velocity window exists.
* Selection: `representative` cases are a seeded random sample of eligible cases.
  `illustrative` is the eligible case with the largest model recovery debt. It is
  explicitly labelled as chosen for illustration, not as typical.
The full eligibility funnel is reported, so nothing is selected silently.
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence, TypeVar

import duckdb

from pose2pitch.data import derived_store
from pose2pitch.data.event_windows import EVENT_WINDOWS_VERSION
from pose2pitch.research.experiment import load_evidence_run
from pose2pitch.space.interception import PlayerState
from pose2pitch.space.kinematics import KINEMATICS_VERSION
from pose2pitch.body.orientation import RESOLVER_VERSION, angular_difference_deg
from pose2pitch.space.pitch_geometry import own_goal_xy
from pose2pitch.body.pose_features import FEATURES_VERSION
from pose2pitch.space.reachability import MotionParams, PoseParams
from pose2pitch.space.tactical_metrics import METRICS_VERSION, defensive_recovery_debt

T = TypeVar("T")

REPORT_VERSION = "post_match_report_v1"
CASE_RULE_VERSION = "case_rule_v1"

LIMITATIONS = (
    "Only two pose-enabled matches from one league; results are internal to them.",
    "Pose exists only for detected players and has substantial missingness.",
    "Pose and tracking are produced separately and may be slightly misaligned (median XY offset 0.36 m in the audit).",
    "Pose uncertainty varies by joint and frame; thresholds on p90_mae_cm are applied and reported.",
    (
        "Torso facing has a 180-degree ambiguity resolved by facing_v2 (docs/architecture.md); "
        "unresolved frames are excluded, never "
        "guessed."
    ),
    "DRS and the docs/methods-and-metrics.md metrics are project-defined and EXPERIMENTAL, not industry ground truth.",
    (
        "Reachability parameters are coverage calibrations, not physiological capacities; pose turn parameters are "
        "uncalibrated."
    ),
    "The 3D reconstruction is synthetic; it is not source video.",
)
NOT_CLAIMED = (
    "causal effects of players or actions",
    "player quality rankings",
    "what any player saw or perceived",
    "correctness of decisions",
    "medical or injury inference",
)


@dataclass(frozen=True)
class CaseRule:
    """The pre-declared case-study rule (`case_rule_v1`): eligibility gates, sample size and seed."""

    event_type: str = "on_ball_engagement"
    selection_rule: str = "engagement_start_m3p3"
    max_pose_offset_ms: int = 20
    min_orientation_confidence: float = 80.0
    max_worst_core_error_cm: float = 10.0
    max_distance_m: float = 10.0
    n_representative: int = 3
    seed: int = 20261010
    version: str = CASE_RULE_VERSION


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[dict[str, Any]]:
    """Run a query and return the rows as dictionaries."""
    cursor = con.execute(sql, params or [])
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _clock_label(timestamp_ms: int | None) -> str | None:
    """SkillCorner match clock as mm:ss (period-relative meaning: always shown with the period)."""
    if timestamp_ms is None:
        return None
    seconds = int(timestamp_ms) // 1000
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _materialized(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[str, dict]:
    """Catalog entries of the derived tables materialized for the match at their current versions."""
    return {
        e["table_name"]: e
        for e in derived_store.catalog(con, match_id=match_id)
        if derived_store.TABLES.get(e["table_name"])
        and e["metric_version"] == derived_store.TABLES[e["table_name"]].metric_version
    }


def motion_from_settings(settings: dict) -> MotionParams:
    """Reachability motion parameters from the settings (`reachability_display`), with defaults."""
    cfg = settings.get("research", {}).get("reachability_display", {})
    return MotionParams(cfg.get("reaction_s", 0.2), cfg.get("max_accel_mps2", 7.0), cfg.get("max_speed_mps", 8.0))


# --------------------------------------------------------------------------- case studies


def case_candidates(con: duckdb.DuckDBPyConnection, match_id: int, rule: CaseRule = CaseRule()) -> list[dict[str, Any]]:
    """One row per engagement anchor with engager/carrier tracking and the nearest pose row."""
    return _rows(
        con,
        f"""
        WITH w AS (
            SELECT ew.event_id, ew.period, ew.anchor_timestamp_ms, ew.anchor_clock_ms, ew.player_id AS engager_id,
                   ew.team_id, de.event_subtype, de.attacking_side,
                   TRY_CAST(json_extract_string(de.raw_json, '$.player_in_possession_id') AS BIGINT) AS carrier_id
            FROM event_window ew JOIN dynamic_events de ON de.match_id = ew.match_id AND de.event_id = ew.event_id
            WHERE ew.match_id = ? AND ew.selection_rule = ? AND ew.metric_version = ? AND ew.event_type = ?),
        pose AS (
            SELECT w.event_id, pf.timestamp_ms AS pose_timestamp_ms, pf.pose_present,
                pf.facing_status, pf.torso_facing_deg,
                   pf.orientation_confidence, pf.worst_core_error_cm, pf.head_torso_delta_deg
            FROM w JOIN pose_features_25hz pf ON pf.match_id = ? AND pf.metric_version = ? AND pf.period = w.period
                 AND pf.player_id = w.engager_id
                 AND pf.timestamp_ms BETWEEN w.anchor_timestamp_ms - {int(rule.max_pose_offset_ms)}
                                         AND w.anchor_timestamp_ms + {int(rule.max_pose_offset_ms)}
            QUALIFY row_number() OVER (PARTITION BY w.event_id
                                       ORDER BY abs(pf.timestamp_ms - w.anchor_timestamp_ms), pf.timestamp_ms) = 1)
        SELECT w.*, e.x_m AS e_x, e.y_m AS e_y, e.vx_mps AS e_vx, e.vy_mps AS e_vy, e.is_detected AS e_detected,
               c.x_m AS c_x, c.y_m AS c_y, c.is_detected AS c_detected, pose.* EXCLUDE (event_id)
        FROM w
        LEFT JOIN player_kinematics_10hz e ON e.match_id = ? AND e.metric_version = ? AND e.period = w.period
             AND e.timestamp_ms = w.anchor_timestamp_ms AND e.player_id = w.engager_id
        LEFT JOIN player_kinematics_10hz c ON c.match_id = ? AND c.metric_version = ? AND c.period = w.period
             AND c.timestamp_ms = w.anchor_timestamp_ms AND c.player_id = w.carrier_id
        LEFT JOIN pose ON pose.event_id = w.event_id
        ORDER BY w.anchor_clock_ms, w.event_id""",
        [
            match_id,
            rule.selection_rule,
            EVENT_WINDOWS_VERSION,
            rule.event_type,
            match_id,
            FEATURES_VERSION,
            match_id,
            KINEMATICS_VERSION,
            match_id,
            KINEMATICS_VERSION,
        ],
    )


def exclusion_reason(row: dict[str, Any], rule: CaseRule) -> str | None:
    """First failed eligibility condition (ordered as documented), or None if eligible."""
    if row["carrier_id"] is None:
        return "carrier_unknown"
    if row["e_x"] is None or row["c_x"] is None:
        return "not_in_tracking_at_anchor"
    if not row["e_detected"] or not row["c_detected"]:
        return "not_detected_at_anchor"
    if math.hypot(row["e_x"] - row["c_x"], row["e_y"] - row["c_y"]) > rule.max_distance_m:
        return "too_far_from_carrier"
    if row["pose_timestamp_ms"] is None:
        return "no_pose_observation_within_offset"
    if not row["pose_present"]:
        return "pose_observation_empty"
    if row["facing_status"] != "resolved":
        return "facing_not_resolved"
    if row["orientation_confidence"] is None or row["orientation_confidence"] < rule.min_orientation_confidence:
        return "facing_confidence_below_threshold"
    if row["worst_core_error_cm"] is None or row["worst_core_error_cm"] > rule.max_worst_core_error_cm:
        return "pose_uncertainty_above_threshold"
    if row["e_vx"] is None or row["e_vy"] is None:
        return "no_complete_velocity_window"
    return None


def describe_case(
    row: dict[str, Any],
    names: dict[int, str],
    pitch_length_m: float,
    motion: MotionParams,
    pose: PoseParams = PoseParams(),
) -> dict[str, Any]:
    """Observed, estimated and model statements for one eligible engagement (claim-labelled)."""
    distance = math.hypot(row["e_x"] - row["c_x"], row["e_y"] - row["c_y"])
    bearing = math.degrees(math.atan2(row["c_y"] - row["e_y"], row["c_x"] - row["e_x"]))
    facing_offset = angular_difference_deg(row["torso_facing_deg"], bearing)
    goal = own_goal_xy(row["attacking_side"], pitch_length_m)
    debt = None
    if goal is not None:
        state = PlayerState(
            row["engager_id"], (row["e_x"], row["e_y"]), (row["e_vx"], row["e_vy"]), row["torso_facing_deg"]
        )
        debt = defensive_recovery_debt(state, (row["c_x"], row["c_y"]), goal, motion, pose)
    clock = _clock_label(row["anchor_timestamp_ms"])
    defender, carrier = (
        names.get(row["engager_id"], str(row["engager_id"])),
        names.get(row["carrier_id"], str(row["carrier_id"])),
    )
    text = (
        f"At {clock} (period {row['period']}), {defender} engages {carrier} ({row['event_subtype'] or 'engagement'}) "
        f"at {distance:.1f} m. "
        f"The estimated torso facing (facing_v2, confidence {row['orientation_confidence']:.0f}) is "
        f"{facing_offset:.0f}° from the direction to the ball carrier."
    )
    if debt and debt["status"] == "available":
        text += (
            f" Under reach_pose_v1 (uncalibrated turn parameters) the estimated additional time to the goal-side "
            f"cover point attributable to orientation is {debt['recovery_debt_s']:.2f} s."
        )
    return {
        "event_id": row["event_id"],
        "period": row["period"],
        "anchor_timestamp_ms": row["anchor_timestamp_ms"],
        "clock": clock,
        "defender_id": row["engager_id"],
        "carrier_id": row["carrier_id"],
        "observed": {"distance_m": round(distance, 2), "engagement_subtype": row["event_subtype"]},
        "estimated": {
            "torso_facing_deg": row["torso_facing_deg"],
            "facing_offset_to_carrier_deg": round(facing_offset, 1),
            "orientation_confidence": row["orientation_confidence"],
            "worst_core_error_cm": row["worst_core_error_cm"],
            "pose_offset_ms": row["pose_timestamp_ms"] - row["anchor_timestamp_ms"],
        },
        "model": {
            "recovery_debt_s": debt["recovery_debt_s"] if debt else None,
            "t_xy_s": debt["t_xy_s"] if debt else None,
            "model_versions": {"reach_pose": "reach_pose_v1", "metrics": METRICS_VERSION},
        },
        "text": text,
    }


def representative_sample(eligible: Sequence[T], rule: CaseRule = CaseRule()) -> list[T]:
    """The pre-declared representative case studies: `rule.n_representative` drawn with `rule.seed`.

    `eligible` must be in `case_candidates` order (playback clock, then event id). The draw depends only on
    that order and its length, so the reports and Insights select the same engagements.
    """
    return random.Random(rule.seed).sample(list(eligible), min(rule.n_representative, len(eligible)))


def select_case_studies(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    names: dict[int, str],
    pitch_length_m: float,
    motion: MotionParams,
    rule: CaseRule = CaseRule(),
) -> dict[str, Any]:
    """Case-study section of a report: the case_rule_v1 funnel, representative cases and the illustrative case."""
    candidates = case_candidates(con, match_id, rule)
    funnel: dict[str, int] = {}
    eligible = []
    for row in candidates:
        reason = exclusion_reason(row, rule)
        funnel[reason or "eligible"] = funnel.get(reason or "eligible", 0) + 1
        if reason is None:
            eligible.append(row)
    described = [describe_case(row, names, pitch_length_m, motion) for row in eligible]
    representative = sorted(
        representative_sample(described, rule), key=lambda c: (c["period"], c["anchor_timestamp_ms"])
    )
    with_debt = [c for c in described if c["model"]["recovery_debt_s"] is not None]
    illustrative = (
        max(with_debt, key=lambda c: (c["model"]["recovery_debt_s"], -c["anchor_timestamp_ms"])) if with_debt else None
    )
    return {
        "rule": asdict(rule),
        "n_candidates": len(candidates),
        "funnel": dict(sorted(funnel.items())),
        "n_eligible": len(eligible),
        "representative": representative,
        "illustrative": illustrative,
        "illustrative_note": "selected for the largest model recovery debt; "
        "illustrates the model, not a typical moment",
        "status": "available" if eligible else "no_eligible_case",
    }


# --------------------------------------------------------------------------- report


def _experiment_results(root: Path, match_id: int) -> list[dict[str, Any]]:
    """Held-out results where `match_id` is the test match, from committed, clean, non-superseded runs."""
    out = []
    found = load_evidence_run(root / "outputs" / "experiments" / "exp_20261010_reachability_xy_baseline_v02")
    if found:
        run, metrics = found
        fold = next((f for f in metrics["folds"] if f["held_out_match"] == match_id), None)
        if fold:
            h = fold["by_horizon"]["1000"]
            out.append(
                {
                    "experiment_id": run["experiment_id"],
                    "level": "comparative_predictive",
                    "text": (
                        "Held out on this match, damped-velocity extrapolation (M2) "
                        "predicts 1 s ahead with median error "
                        f"{h['M2']['median']:.2f} m "
                        f"(95% CI {h['M2']['median_ci95'][0]:.2f}–{h['M2']['median_ci95'][1]:.2f}), "
                        f"against {h['M0']['median']:.2f} m for a static-position baseline. The calibrated reachable "
                        f"disk covers {100 * h['R_coverage']['value']:.1f}% of 1 s outcomes."
                    ),
                    "context": {
                        "match_ids": [match_id],
                        "n": h["M2"]["n"],
                        "split": "leave-one-match-out (trained on the other match)",
                        "baseline": "static position (M0)",
                        "metric_version": "reach_xy_v1",
                        "uncertainty": "95% block bootstrap over player x period",
                        "git_commit": run.get("git_commit"),
                    },
                }
            )
    found = load_evidence_run(root / "outputs" / "experiments" / "exp_20261010_pass_choice_xy_v01")
    if found:
        run, metrics = found
        fold = next((f for f in metrics["folds"] if f["held_out_match"] == match_id), None)
        if fold:
            cl, b1, diff = fold["models"]["CL"]["top1"], fold["models"]["B1_nearest"]["top1"], fold["CL_minus_B1_top1"]
            out.append(
                {
                    "experiment_id": run["experiment_id"],
                    "level": "comparative_predictive",
                    "text": (
                        f"Held out on this match, decision-time XY opportunity features identify the targeted teammate "
                        f"with top-1 accuracy {cl[0]:.3f}, "
                        f"against {b1[0]:.3f} for the nearest teammate (paired difference "
                        f"{diff[0]:+.3f}, 95% CI {diff[1]:+.3f} to {diff[2]:+.3f})."
                    ),
                    "context": {
                        "match_ids": [match_id],
                        "n": fold["n_test_decisions"],
                        "split": "leave-one-match-out",
                        "baseline": "nearest teammate (B1); uniform (B0)",
                        "metric_version": "opportunities_v1",
                        "inclusion": (
                            "player_possession ending in a pass with a targeted teammate, both tracked 0.3 s "
                            "before release"
                        ),
                        "uncertainty": "95% block bootstrap over carrier x period",
                        "git_commit": run.get("git_commit"),
                    },
                }
            )
    out.extend(_pose_ablation_results(root, match_id))
    out.extend(_pose_arm_results(root, match_id))
    return out


POSE_ABLATION_EXPERIMENT = "exp_20261010_pose_reachability_ablation_v01"
POSE_ABLATION_VERDICT = (
    "S1 (direction change) not met; S2 (1 s displacement) met with a small effect; S3 "
    "(reachable-area tightness) not met"
)


def pose_experiment_status(root: Path) -> dict[str, Any]:
    """Status of the pre-registered pose ablation for the product surfaces (Insights, Match Studio).

    `evidence_recorded` once a completed, clean evidence run is committed, with the verdict recorded in its
    README; `pre_registered_blocked` otherwise. Never inferred from smoke or dirty runs.
    """
    if load_evidence_run(root / "outputs" / "experiments" / POSE_ABLATION_EXPERIMENT) is None:
        return {"experiment_id": POSE_ABLATION_EXPERIMENT, "status": "pre_registered_blocked", "summary": None}
    return {"experiment_id": POSE_ABLATION_EXPERIMENT, "status": "evidence_recorded", "summary": POSE_ABLATION_VERDICT}


def _pose_ablation_results(root: Path, match_id: int) -> list[dict[str, Any]]:
    """Held-out results of the pose ablation for one match, or a single 'no claim' line."""
    exp = POSE_ABLATION_EXPERIMENT
    found = load_evidence_run(root / "outputs" / "experiments" / exp)
    if found is None:
        return [
            {
                "experiment_id": exp,
                "level": "none",
                "context": {},
                "text": "Whether pose improves movement prediction: pre-registered; "
                "no evidence run recorded; no claim.",
            }
        ]
    run, metrics = found
    a = next((f for f in metrics["A_direction_change"]["folds"] if f["held_out"] == str(match_id)), None)
    b = next((f for f in metrics["B_displacement"]["folds"] if f["held_out"] == str(match_id)), None)
    if a is None or b is None or "arms" not in a:
        return []
    torso = a["arms"]["torso"]["log_loss_minus_xy"]
    disp = b["by_horizon"]["1000"]
    d = disp["pose_minus_xy_residual_mean"]
    return [
        {
            "experiment_id": exp,
            "level": "comparative_predictive",
            "text": (
                f"Held out on this match, adding torso facing to XY kinematics changes direction-change log-loss by "
                f"{torso[0]:+.4f} (95% CI {torso[1]:+.4f} to {torso[2]:+.4f}); "
                "the pre-registered criterion S1 needed a CI "
                f"below 0 on both matches and is not met overall. Pose terms reduce the 1 s displacement error by "
                f"{1000 * -d[0]:.1f} mm ({100 * -d[0] / disp['xy_residual_mean_error_m']:.1f}%; "
                f"CI {1000 * -d[2]:.1f} to "
                f"{1000 * -d[1]:.1f} mm), a small effect (S2 met overall). S3, reachable-area tightness, is not met."
            ),
            "context": {
                "match_ids": [match_id],
                "n": {"direction_change": a["n_test"], "displacement_1s": disp["n_test"]},
                "split": "leave-one-match-out",
                "baseline": "XY kinematics (same anchors)",
                "inclusion": "detected players with resolved facing_v2 at the anchor",
                "metric_version": "ablation_v1/facing_v2",
                "uncertainty": "95% block bootstrap over player x period",
                "git_commit": run.get("git_commit"),
            },
        }
    ]


def _pose_arm_results(root: Path, match_id: int) -> list[dict[str, Any]]:
    """Held-out result of the pass-choice pose arm for one match (empty if not evaluated)."""
    exp = "exp_20261010_pass_choice_xy_v01"
    found = load_evidence_run(root / "outputs" / "experiments" / exp / "pose_arm")
    if found is None:
        return []
    run, metrics = found
    fold = next((f for f in metrics["evaluation"]["folds"] if f["held_out_match"] == match_id), None)
    if fold is None or fold.get("status") != "evaluated":
        return []
    xy, pose = fold["models"]["XY_nested"]["top1"], fold["models"]["XY_pose_nested"]["top1"]
    d = fold["primary_pose_minus_xy_loglik"]
    return [
        {
            "experiment_id": f"{exp} (pose arm)",
            "level": "comparative_predictive",
            "text": (
                f"Held out on this match, in decisions where the carrier's head was measured, adding head-based "
                f"visual-access features 0.3 s before release raises top-1 accuracy for the targeted teammate from "
                f"{xy[0]:.3f} to {pose[0]:.3f} (log-likelihood gain {d[0]:+.3f}, 95% CI {d[1]:+.3f} to {d[2]:+.3f}; "
                "pre-registered criterion met). "
                "An exploratory analysis found the gain much smaller when the decision is "
                f"taken 1.0-1.5 s before release, so it is mainly a late predictor. It is not evidence about "
                f"awareness or perception."
            ),
            "context": {
                "match_ids": [match_id],
                "n": fold["n_test_decisions_eligible"],
                "split": "leave-one-match-out",
                "baseline": "XY conditional logit on the same eligible decisions",
                "metric_version": "choice_pose_v1",
                "inclusion": "pass decisions with a measured carrier head within ±20 ms",
                "uncertainty": "95% block bootstrap over carrier x period",
                "git_commit": run.get("git_commit"),
            },
        }
    ]


def match_report(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    settings: dict,
    root: Path,
    rule: CaseRule = CaseRule(),
    code_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Post-match report of one match (post_match_report_v1, docs/research.md).

    `code_state`: git state captured by the caller before writing any output (batch
    builds), so a report never records a worktree dirtied by an earlier report of the
    same run.
    """
    match = _rows(
        con,
        """SELECT match_id, date_time, home_team_name, away_team_name, home_score, away_score,
                                 pitch_length, pitch_width FROM matches WHERE match_id = ?""",
        [match_id],
    )
    if not match:
        raise KeyError(f"match {match_id} is not in the store")
    match = match[0]
    derived = _materialized(con, match_id)
    clocks = derived_store.match_clocks(con, match_id)
    sources = _rows(
        con,
        "SELECT role, sha256, upstream_revision, verified_against FROM source_files WHERE match_id = ? ORDER BY role",
        [match_id],
    )
    pose_status = (
        "full"
        if any(s["role"] == "bodypose" for s in sources)
        else "sample"
        if any(s["role"] == "bodypose_sample" for s in sources)
        else "unavailable"
    )
    names = {
        r["player_id"]: r["short_name"] or f"{r['first_name']} {r['last_name']}"
        for r in _rows(
            con, "SELECT player_id, short_name, first_name, last_name FROM players WHERE match_id = ?", [match_id]
        )
    }

    coverage: dict[str, Any] = {
        "periods": [
            {"period": c.period, "duration_s": round((c.end_timestamp_ms - c.start_timestamp_ms) / 1000, 1)}
            for c in clocks
        ]
    }
    tracking = _rows(
        con,
        """SELECT COUNT(*) AS rows, AVG(CASE WHEN is_detected THEN 1.0 ELSE 0.0 END) AS detected_share,
                                    COUNT(DISTINCT player_id) AS players
                             FROM tracking_players WHERE match_id = ? AND period IS NOT NULL""",
        [match_id],
    )[0]
    coverage["tracking"] = {
        "player_rows": tracking["rows"],
        "detected_share": round(tracking["detected_share"] or 0.0, 4),
        "players": tracking["players"],
        "label": "observed (detected) vs extrapolated, SOURCE flag",
    }
    claims = [
        {
            "level": "descriptive",
            "text": (
                f"Tracking provides {tracking['rows']:,} player-frames at 10 Hz for {tracking['players']} players; "
                f"{100 * (tracking['detected_share'] or 0):.1f}% are detected rather than extrapolated."
            ),
            "context": {
                "match_ids": [match_id],
                "n": tracking["rows"],
                "inclusion": "rows with a period (in play clock)",
            },
        }
    ]
    if "pose_features_25hz" in derived:
        pose = _rows(
            con,
            """SELECT COUNT(*) AS n, AVG(CASE WHEN pose_present THEN 1.0 ELSE 0.0 END) AS present,
                                    AVG(CASE WHEN facing_status = 'resolved' THEN 1.0 ELSE 0.0 END)
                                        / NULLIF(AVG(CASE WHEN pose_present THEN 1.0 ELSE 0.0 END), 0)
                                            AS resolved_of_present,
                                    (MAX(timestamp_ms) - MIN(timestamp_ms)) / 1000.0 AS span_s,
                                    MEDIAN(worst_core_error_cm) AS median_worst_core_error_cm
                             FROM pose_features_25hz WHERE match_id = ? AND metric_version = ?""",
            [match_id, FEATURES_VERSION],
        )[0]
        statuses = dict(
            con.execute(
                """SELECT facing_status, COUNT(*) FROM pose_features_25hz WHERE match_id = ? AND metric_version = ?
                                       GROUP BY 1 ORDER BY 1""",
                [match_id, FEATURES_VERSION],
            ).fetchall()
        )
        coverage["pose"] = {
            "status": pose_status,
            "observations": pose["n"],
            "present_share": round(pose["present"] or 0, 4),
            "resolved_share_of_present": round(pose["resolved_of_present"] or 0, 4),
            "facing_status_counts": statuses,
            "time_span_s": pose["span_s"],
            "median_worst_core_error_cm": pose["median_worst_core_error_cm"],
            "versions": {"features": FEATURES_VERSION, "facing": RESOLVER_VERSION},
        }
        scope = (
            "the official ~12 s sample only (not representative of the match)"
            if pose_status == "sample"
            else "the full match"
        )
        claims.append(
            {
                "level": "descriptive",
                "text": (
                    f"Pose covers {scope}: {pose['n']:,} player observations, {100 * (pose['present'] or 0):.1f}% with "
                    f"joints; facing_v2 resolves {100 * (pose['resolved_of_present'] or 0):.1f}% of those."
                ),
                "context": {
                    "match_ids": [match_id],
                    "n": pose["n"],
                    "quality_threshold": "facing_v2 gates (p90 <= 15 cm)",
                    "metric_version": f"{FEATURES_VERSION}/{RESOLVER_VERSION}",
                },
            }
        )
    else:
        coverage["pose"] = {
            "status": pose_status,
            "observations": 0,
            "note": "no pose observations materialized for this match",
        }
    if "event_window" in derived:
        coverage["event_windows"] = dict(
            con.execute(
                """SELECT selection_rule, COUNT(*) FROM event_window
            WHERE match_id = ? AND metric_version = ? GROUP BY 1 ORDER BY 1""",
                [match_id, EVENT_WINDOWS_VERSION],
            ).fetchall()
        )
    coverage["events"] = dict(
        con.execute(
            "SELECT event_type, COUNT(*) FROM dynamic_events WHERE match_id = ? GROUP BY 1 ORDER BY 1", [match_id]
        ).fetchall()
    )

    missing = [t for t in ("event_window", "player_kinematics_10hz", "pose_features_25hz") if t not in derived]
    if missing:
        cases = {
            "status": "unavailable",
            "reason": f"derived tables not materialized for this match: {', '.join(missing)}",
            "rule": asdict(rule),
        }
    else:
        cases = select_case_studies(
            con, match_id, names, float(match["pitch_length"]), motion_from_settings(settings), rule
        )

    from pose2pitch.research.experiment import git_state

    return {
        "report_version": REPORT_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "match": {**match, "date_time": str(match["date_time"])},
        "lineage": {
            "upstream_revision": sorted({s["upstream_revision"] for s in sources if s["upstream_revision"]}),
            "sources": sources,
            "pose_status": pose_status,
            "code": code_state or git_state(root),
            "derived_tables": {
                k: {
                    "metric_version": v["metric_version"],
                    "input_fingerprint": v["input_fingerprint"],
                    "code_commit": v["code_commit"],
                }
                for k, v in sorted(derived.items())
            },
        },
        "coverage": coverage,
        "claims": claims,
        "results": _experiment_results(root, match_id),
        "case_studies": cases,
        "limitations": list(LIMITATIONS),
        "not_claimed": list(NOT_CLAIMED),
        "clock_note": (
            "times are the SkillCorner match clock (mm:ss) with the period; the clock repeats 45:00+ in " "both halves"
        ),
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Render a post-match report as Markdown (claims, results, case studies, limitations)."""
    m = report["match"]
    lines = [
        f"# Post-match report: {m['home_team_name']} {m['home_score']}–{m['away_score']} {m['away_team_name']}",
        "",
        f"Match `{m['match_id']}` · {m['date_time'][:10]} · report `{report['report_version']}` · generated "
        f"{report['generated_at_utc']} · code `{str(report['lineage']['code'].get('git_commit'))[:7]}`"
        f"{' (dirty)' if report['lineage']['code'].get('dirty_worktree') else ''}",
        "",
        "> All analytics are EXPERIMENTAL. Observed = tracking/events; estimated = pose-derived; model = reachability.",
        "> Nothing here states what a player saw, intended or should have done.",
        "",
        "## Data coverage (descriptive)",
        "",
    ]
    lines += [f"- {c['text']}" for c in report["claims"]]
    pose = report["coverage"]["pose"]
    lines += [f"- Pose status: **{pose['status']}**" + (f" — {pose['note']}" if pose.get("note") else ""), ""]
    if report["coverage"].get("event_windows"):
        lines += ["| Event window rule | Windows |", "|---|---:|"]
        lines += [f"| `{k}` | {v:,} |" for k, v in report["coverage"]["event_windows"].items()]
        lines.append("")
    lines += ["## Held-out results for this match", ""]
    for r in report["results"]:
        lines.append(f"- **{r['level'].replace('_', ' ')}** — {r['text']} (`{r['experiment_id']}`)")
        ctx = r.get("context") or {}
        if ctx:
            lines.append("  - context: " + "; ".join(f"{k}: {v}" for k, v in ctx.items() if k != "match_ids"))
    cases = report["case_studies"]
    lines += ["", f"## Case studies (`{cases['rule']['version']}`)", ""]
    if cases["status"] == "unavailable":
        lines.append(f"Unavailable: {cases['reason']}.")
    else:
        lines.append(
            f"{cases['n_candidates']} engagement anchors; {cases['n_eligible']} eligible under the pre-declared rule."
        )
        lines += ["", "| Eligibility funnel | Anchors |", "|---|---:|"]
        lines += [f"| {k.replace('_', ' ')} | {v} |" for k, v in cases["funnel"].items()]
        if cases["representative"]:
            lines += ["", "**Representative (seeded random sample of eligible cases):**", ""]
            lines += [f"- {c['text']} (`{c['event_id']}`)" for c in cases["representative"]]
        if cases["illustrative"]:
            lines += [
                "",
                f"**Illustrative** ({cases['illustrative_note']}):",
                "",
                f"- {cases['illustrative']['text']} (`{cases['illustrative']['event_id']}`)",
            ]
        if cases["status"] == "no_eligible_case":
            lines += ["", "No anchor meets the rule; no case study is shown rather than relaxing the rule."]
    lines += ["", "## Limitations", ""] + [f"- {x}" for x in report["limitations"]]
    lines += ["", "## Not claimed", ""] + [f"- {x}" for x in report["not_claimed"]]
    return "\n".join(lines) + "\n"
