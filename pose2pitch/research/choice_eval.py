"""Pose arm of the pass-target-choice experiment (choice_pose_v1).

Pre-registered for `exp_20261010_pass_choice_xy_v01` (docs/research.md): adding the
carrier's visual-access features for each option (`p_visible`, angle from the head) to
the XY conditional logit must increase held-out mean log-likelihood, with the paired
95 % CI excluding 0 on both held-out matches. The README section "Pose-arm analysis
plan" fixes every operational detail. It was written before any full pose archive was
available.

* Head at decision time: the carrier's nearest 25 Hz pose observation within ±20 ms of
  the 10 Hz decision frame (explicit rate conversion; the same period; never assumed to
  share frame ids). The head direction is label-free (`head_estimate`, p90 gate),
  and its uncertainty widens the field of view (`p_fov`). A decision without a usable
  head is *ineligible*. Head direction is never imputed.
* Primary comparison: nested models on the identical eligible decision set, trained on
  the training match and scored on the held-out match.
* Secondary comparison (reported, not a criterion): the established XY model trained
  on *all* training decisions, scored on the same eligible test decisions.
* Descriptive: option-level calibration (reliability table and ECE), and missingness
  bias (eligible vs ineligible decisions under the XY model).
"""

from __future__ import annotations

import json
from typing import Any, Hashable, Sequence

import duckdb
import numpy as np

from pose2pitch.research.decisions import OPTION_FEATURES, option_matrix
from pose2pitch.research.evaluation import (
    block_bootstrap_ci,
    calibration_table,
    expected_calibration_error,
    fit_conditional_logit,
    group_splits,
    paired_block_bootstrap_diff,
)
from pose2pitch.body.orientation import FacingPolicy, resolve_facing
from pose2pitch.space.visual_access import VisionParams, head_estimate, target_access

CHOICE_POSE_VERSION = "choice_pose_v1"
POSE_OPTION_FEATURES = ("p_visible", "angle_from_head")
MAX_POSE_OFFSET_MS = 20


def nearest_pose(
    con: duckdb.DuckDBPyConnection, match_id: int, decisions: Sequence[dict], max_offset_ms: int = MAX_POSE_OFFSET_MS
) -> dict[int, dict]:
    """Nearest pose observation of each decision's carrier.

    Returns `{decision index: {timestamp_ms, joints_json, source_observation}}`.

    Joined on (period, player) and |pose ts − decision ts| ≤ max_offset_ms. A *measured*
    observation (joints present) is preferred over an empty one anywhere in the window,
    matching `pose2pitch/research/anchors.py` / `pose2pitch/match/frame_state.py`. Then nearest |Δt|, the earlier
    timestamp, and `source_observation` (deterministic for repeated time keys). Decisions
    without any observation in the window are absent from the result.
    """
    if not decisions:
        return {}
    keys = {
        "k": np.arange(len(decisions), dtype=np.int64),
        "period": np.array([d["period"] for d in decisions], dtype=np.int64),
        "player_id": np.array([d["carrier"] for d in decisions], dtype=np.int64),
        "ts": np.array([d["timestamp_ms"] for d in decisions], dtype=np.int64),
    }
    con.register("_choice_keys", keys)
    try:
        rows = con.execute(
            f"""
            SELECT q.k, p.timestamp_ms, p.joints_json, p.source_observation
            FROM _choice_keys q JOIN pose_skeletons p
              ON p.match_id = ? AND p.period = q.period AND p.player_id = q.player_id
             AND p.timestamp_ms BETWEEN q.ts - {int(max_offset_ms)} AND q.ts + {int(max_offset_ms)}
            QUALIFY row_number() OVER (
                PARTITION BY q.k
                ORDER BY (p.joints_json IS NOT NULL AND p.joints_json NOT IN ('null', '{{}}')) DESC,
                         abs(p.timestamp_ms - q.ts), p.timestamp_ms, p.source_observation) = 1""",
            [match_id],
        ).fetchall()
    finally:
        con.unregister("_choice_keys")
    return {
        int(k): {"timestamp_ms": int(ts), "joints_json": text, "source_observation": None if obs is None else int(obs)}
        for k, ts, text, obs in rows
    }


def attach_carrier_vision(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    decisions: list[dict],
    policy: FacingPolicy = FacingPolicy(),
    vision: VisionParams = VisionParams(),
    max_offset_ms: int = MAX_POSE_OFFSET_MS,
) -> list[dict]:
    """Attach the carrier's measured head direction and visual access to each decision.

    Adds `d["pose"]` (status and head metadata) and, for eligible decisions, per-option
    `p_visible` and `angle_from_head_deg`. Status: eligible | no_pose_observation |
    pose_empty | head_unavailable.
    """
    found = nearest_pose(con, match_id, decisions, max_offset_ms)
    for k, d in enumerate(decisions):
        hit = found.get(k)
        info: dict[str, Any] = {
            "version": CHOICE_POSE_VERSION,
            "status": "no_pose_observation",
            "offset_ms": None,
            "head_method": None,
            "spread_deg": None,
            "head_error_cm": None,
            "head_torso_delta_deg": None,
        }
        for o in d["options"]:
            o["p_visible"], o["angle_from_head_deg"] = None, None
        if hit is not None:
            info["offset_ms"] = hit["timestamp_ms"] - d["timestamp_ms"]
            joints = json.loads(hit["joints_json"]) if hit["joints_json"] else None
            if not joints:
                info["status"] = "pose_empty"
            else:
                head = head_estimate(joints, policy, vision)
                facing = resolve_facing(joints, policy)
                if facing["status"] == "resolved":
                    info["head_torso_delta_deg"] = facing["head_torso_delta_deg"]
                if head is None:
                    info["status"] = "head_unavailable"
                else:
                    info.update(
                        status="eligible",
                        head_method=head["method"],
                        spread_deg=head["spread_deg"],
                        head_error_cm=head["error_cm"],
                    )
                    others = [xy for pid, xy in d["positions"].items() if pid != d["carrier"]]
                    access = target_access(
                        d["carrier_xy"],
                        head,
                        [o["target_xy"] for o in d["options"]],
                        others,
                        d.get("carrier_speed"),
                        vision,
                    )
                    for o, a in zip(d["options"], access):
                        o["p_visible"], o["angle_from_head_deg"] = a["p_visible"], a["angle_from_head_deg"]
        d["pose"] = info
    return decisions


def pose_option_matrix(decisions: list[dict]) -> dict[str, np.ndarray]:
    """`option_matrix` plus `x_pose` (p_visible, angle from head / 180) and per-decision eligibility."""
    m = option_matrix(decisions)
    pose, eligible = [], []
    for d in decisions:
        ok = d.get("pose", {}).get("status") == "eligible"
        eligible.append(ok)
        for o in d["options"]:
            pose.append([o["p_visible"], o["angle_from_head_deg"] / 180.0] if ok else [np.nan, np.nan])
    m["x_pose"] = np.array(pose, dtype=float).reshape(-1, len(POSE_OPTION_FEATURES))
    m["eligible_decision"] = np.array(eligible, dtype=bool)
    m["eligible"] = m["eligible_decision"][m["decision"]]
    m["decision_block"] = decision_blocks(decisions)
    return m


def per_decision(prob: np.ndarray, decision: np.ndarray, chosen: np.ndarray) -> dict[str, np.ndarray]:
    """Per-decision top-1 (ties split), top-3 and log-likelihood of the chosen option."""
    ids = np.unique(decision)
    top1, top3, loglik = [], [], []
    for d in ids:
        idx = np.flatnonzero(decision == d)
        p = prob[idx]
        c = int(np.flatnonzero(chosen[idx])[0])
        best = p.max()
        top1.append(float(p[c] == best) / max(1, int(np.sum(p == best))))
        top3.append(float(c in np.argsort(-p, kind="mergesort")[:3]))
        loglik.append(float(np.log(max(p[c], 1e-12))))
    return {"decision": ids, "top1": np.array(top1), "top3": np.array(top3), "loglik": np.array(loglik)}


def _ci(values: np.ndarray, blocks: Sequence[Hashable], n_boot: int, seed: int) -> tuple[float, float, float]:
    """Block-bootstrap mean and 95% interval of per-decision values."""
    return block_bootstrap_ci(values, blocks, np.mean, n_boot, seed)


def evaluate_pose_arm(m: dict[str, np.ndarray], l2: float = 1.0, n_boot: int = 1000, seed: int = 20261010) -> dict:
    """Leave-one-match-out evaluation of the pre-registered pose arm (see module docstring)."""
    xy, xyp = m["x"], np.column_stack([m["x"], m["x_pose"]])
    out = {"version": CHOICE_POSE_VERSION, "folds": []}
    for held_out, train, test in group_splits(m["group"]):
        e_train, e_test = train & m["eligible"], test & m["eligible"]
        fold: dict[str, Any] = {
            "held_out_match": int(held_out),
            "n_train_decisions_eligible": int(len(np.unique(m["decision"][e_train]))),
            "n_test_decisions_eligible": int(len(np.unique(m["decision"][e_test]))),
            "n_test_decisions_all": int(len(np.unique(m["decision"][test]))),
        }
        if fold["n_train_decisions_eligible"] < 30 or fold["n_test_decisions_eligible"] < 30:
            fold["status"] = "insufficient_eligible_decisions"
            out["folds"].append(fold)
            continue
        established = fit_conditional_logit(xy[train], m["decision"][train], m["chosen"][train], l2=l2)
        nested_xy = fit_conditional_logit(xy[e_train], m["decision"][e_train], m["chosen"][e_train], l2=l2)
        nested_pose = fit_conditional_logit(xyp[e_train], m["decision"][e_train], m["chosen"][e_train], l2=l2)
        dec, ch = m["decision"][e_test], m["chosen"][e_test]
        probs = {
            "XY_nested": nested_xy.probabilities(xy[e_test], dec),
            "XY_pose_nested": nested_pose.probabilities(xyp[e_test], dec),
            "XY_established": established.probabilities(xy[e_test], dec),
        }
        scored = {k: per_decision(p, dec, ch) for k, p in probs.items()}
        blocks = np.array([m["decision_block"][int(d)] for d in scored["XY_nested"]["decision"]], dtype=object)
        fold["status"] = "evaluated"
        fold["models"] = {
            k: {s: _ci(v[s], blocks, n_boot, seed) for s in ("top1", "top3", "loglik")} for k, v in scored.items()
        }
        fold["primary_pose_minus_xy_loglik"] = paired_block_bootstrap_diff(
            scored["XY_pose_nested"]["loglik"], scored["XY_nested"]["loglik"], blocks, n_boot, seed
        )
        fold["pose_minus_xy_top1"] = paired_block_bootstrap_diff(
            scored["XY_pose_nested"]["top1"], scored["XY_nested"]["top1"], blocks, n_boot, seed
        )
        fold["secondary_pose_minus_established_loglik"] = paired_block_bootstrap_diff(
            scored["XY_pose_nested"]["loglik"], scored["XY_established"]["loglik"], blocks, n_boot, seed
        )
        fold["calibration"] = {
            k: {"ece": expected_calibration_error(ch, p), "table": calibration_table(ch, p)} for k, p in probs.items()
        }
        fold["coefficients_standardized"] = {
            "XY_pose_nested": dict(
                zip(list(OPTION_FEATURES) + list(POSE_OPTION_FEATURES), map(float, nested_pose.coef))
            )
        }
        # Missingness bias: the established XY model on eligible vs ineligible held-out decisions.
        all_scored = per_decision(
            established.probabilities(xy[test], m["decision"][test]), m["decision"][test], m["chosen"][test]
        )
        elig = m["eligible_decision"][all_scored["decision"]]
        all_blocks = np.array([m["decision_block"][int(d)] for d in all_scored["decision"]], dtype=object)
        fold["missingness_xy_established"] = {
            group: {
                s: (_ci(all_scored[s][mask], all_blocks[mask], n_boot, seed) if mask.sum() else None)
                for s in ("top1", "loglik")
            }
            | {"n": int(mask.sum())}
            for group, mask in (("eligible", elig), ("ineligible", ~elig))
        }
        out["folds"].append(fold)
    evaluated = [f for f in out["folds"] if f.get("status") == "evaluated"]
    out["criterion_met"] = len(evaluated) == len(out["folds"]) == 2 and all(
        f["primary_pose_minus_xy_loglik"][1] > 0 for f in evaluated
    )
    return out


def decision_blocks(decisions: Sequence[dict]) -> np.ndarray:
    """Bootstrap block of each decision: match, period and carrier."""
    return np.array([f"{d['match_id']}:{d['period']}:{d['carrier']}" for d in decisions], dtype=object)


def missingness_descriptives(decisions: Sequence[dict]) -> dict:
    """Eligible vs ineligible decisions: shares and medians of observable covariates (descriptive)."""

    def summary(ds: Sequence[dict]) -> dict[str, Any]:
        """Descriptive summary of one decision subset (detection, feasibility, speed, distance)."""
        if not ds:
            return {"n": 0}
        chosen = [next(o for o in d["options"] if o["chosen"]) for d in ds]
        speeds = [d["carrier_speed"] for d in ds if d.get("carrier_speed") is not None]
        return {
            "n": len(ds),
            "carrier_detected_share": float(np.mean([d["carrier_detected"] for d in ds])),
            "chosen_feasible_share": float(np.mean([o["feasible"] is True for o in chosen])),
            "chosen_receiver_detected_share": float(np.mean([o["receiver_detected"] for o in chosen])),
            "median_carrier_speed_mps": float(np.median(speeds)) if speeds else None,
            "median_chosen_distance_m": float(np.median([o["distance_m"] for o in chosen])),
            "median_chosen_progression_m": float(np.median([o["progression_m"] for o in chosen])),
            "pass_outcome_counts": {
                str(k): int(v) for k, v in zip(*np.unique([str(d.get("pass_outcome")) for d in ds], return_counts=True))
            },
        }

    eligible = [d for d in decisions if d.get("pose", {}).get("status") == "eligible"]
    ineligible = [d for d in decisions if d.get("pose", {}).get("status") != "eligible"]
    out = {"eligible": summary(eligible), "ineligible": summary(ineligible)}
    flags = []
    if eligible and ineligible:
        for key in ("carrier_detected_share", "chosen_feasible_share", "chosen_receiver_detected_share"):
            gap = out["eligible"][key] - out["ineligible"][key]
            if abs(gap) > 0.10:
                flags.append(f"{key} differs by {100 * gap:+.1f} pp")
        outcomes = set(out["eligible"]["pass_outcome_counts"]) | set(out["ineligible"]["pass_outcome_counts"])
        for outcome in sorted(outcomes):
            gap = (
                out["eligible"]["pass_outcome_counts"].get(outcome, 0) / out["eligible"]["n"]
                - out["ineligible"]["pass_outcome_counts"].get(outcome, 0) / out["ineligible"]["n"]
            )
            if abs(gap) > 0.10:
                flags.append(f"pass_outcome={outcome} share differs by {100 * gap:+.1f} pp")
    out["imbalance_flags"] = flags
    return out
