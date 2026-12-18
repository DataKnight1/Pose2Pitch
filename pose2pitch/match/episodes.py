"""Tactical episodes for Match Studio (episode_v1, EXPERIMENTAL analytics; ux_v2).

Definitions: docs/user-guide.md. An episode is one
Dynamic Events `on_ball_engagement` anchor (event window `engagement_start_m3p3`) with
its engager (focal defender) and the ball carrier (`player_in_possession_id`, SOURCE).

The bundle is computed once per episode and cached, so the browser animates it without
per-frame requests. Rules:

* frames are SOURCE 10 Hz tracking keyed by `(period, timestamp_ms)`; windows never
  cross a period;
* pose is joined per 10 Hz frame to the nearest 25 Hz `pose_features_25hz` observation
  within ±20 ms (explicit rate conversion, docs/architecture.md); otherwise it is missing, never
  interpolated or held;
* pose-conditioned quantities exist only where facing_v2 is resolved; there is no
  silent XY fallback;
* narrative text is generated here, with one claim level per sentence, and never uses
  perception, intent, judgement or causal wording (docs/research.md).

The pure functions (`episode_window`, `pose_status`, `focal_series`, `summarize`,
`narrate`) take plain data and are unit-tested without a store.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

import duckdb

from pose2pitch.data import derived_store
from pose2pitch.config import ROOT, SETTINGS
from pose2pitch.data.db import database_path
from pose2pitch.data.event_windows import EVENT_WINDOWS_VERSION
from pose2pitch.research.experiment import load_evidence_run
from pose2pitch.space.interception import BallParams, PlayerState
from pose2pitch.space.kinematics import KINEMATICS_VERSION
from pose2pitch.body.metrics import goal_side_indicator
from pose2pitch.space.opportunities import passing_options_many
from pose2pitch.space.pitch_geometry import attack_sign, own_goal_xy, team_attacking_side
from pose2pitch.body.pose_features import FEATURES_VERSION
from pose2pitch.space.reachability import (
    REACH_POSE_VERSION,
    REACH_XY_VERSION,
    MotionParams,
    PoseParams,
    arrival_time_pose,
    pose_reach_boundaries,
    reachable_disk,
)
from pose2pitch.match.reports import (
    CASE_RULE_VERSION,
    CaseRule,
    case_candidates,
    exclusion_reason,
    motion_from_settings,
    pose_experiment_status,
)
from pose2pitch.data.services import _home_team_side, _pose_source, period_clocks
from pose2pitch.data.sync import to_clock
from pose2pitch.space.tactical_metrics import METRICS_VERSION, goal_side_cover_point

EPISODE_VERSION = "episode_v1"
EPISODE_LIST_VERSION = "episode_list_v1"
BEFORE_MS = 3000
MIN_AFTER_MS = 3000
TAIL_MS = 1500
MAX_AFTER_MS = 12000
NEXT_EVENTS_MS = 5000
POSE_TOLERANCE_MS = 20
REACH_HORIZONS_S = (0.5, 1.0, 1.5)
POSE_HORIZON_S = 1.0
OPTIONS_STEP_MS = 500
COVER_M = 2.0

LIMITATIONS = (
    "Synthetic reconstruction from tracking and pose data; it is not source video.",
    "Reachability parameters (reach_xy_v1) are coverage calibrations at 1 s, not physiological capacities.",
    "The pose-conditioned model (reach_pose_v1, additive turn) uses uncalibrated turn parameters.",
    "Whether pose improves movement prediction is pre-registered but not yet tested (full pose archives unavailable).",
    "Torso facing has a 180-degree ambiguity resolved by facing_v2; unresolved frames show no orientation.",
    "Pose and tracking are produced separately and may be slightly misaligned (median XY offset 0.36 m in the audit).",
    "Passing options are model estimates from positions and velocities, not the players' intentions.",
    "Two matches from one league; nothing here generalizes beyond them.",
)
PHASE_LABELS = {
    "quick_break": "quick break",
    "build_up": "build-up",
    "create": "chance creation",
    "finish": "finishing phase",
    "transition": "transition",
    "counter_attack": "counter-attack",
    "direct": "direct play",
    "set_play": "set play",
    "chaotic": "broken play",
}
SUBTYPE_LABELS = {
    "pressing": "presses",
    "pressure": "pressures",
    "recovery_press": "makes a recovery press on",
    "counter_press": "counter-presses",
    "other": "engages",
}
END_LABELS = {
    "shot": "a shot",
    "pass": "a pass",
    "possession_loss": "a loss of possession",
    "clearance": "a clearance",
    "indirect_regain": "an indirect regain",
    "direct_regain": "a direct regain",
    "foul_suffered": "a foul suffered",
    "foul_committed": "a foul",
    "out_of_play": "the ball going out of play",
    "unknown": "an unclassified end",
}


# --------------------------------------------------------------------------- pure functions


def clock_label(timestamp_ms: int | None) -> str | None:
    """SkillCorner match clock mm:ss.d (always shown with the period)."""
    if timestamp_ms is None:
        return None
    tenths = int(timestamp_ms) // 100
    return f"{tenths // 600:02d}:{tenths // 10 % 60:02d}.{tenths % 10}"


def period_label(period: int | None) -> str:
    """Short period label (`1H`, `2H`, `ET1`, `ET2`, `PEN`, or `?`)."""
    return {1: "1H", 2: "2H", 3: "ET1", 4: "ET2", 5: "PEN"}.get(int(period) if period is not None else 0, "?")


def episode_window(
    anchor_ms: int, event_end_ms: int | None, period_start_ms: int, period_end_ms: int
) -> tuple[int, int]:
    """[anchor − 3 s, min(max(end, anchor + 3 s) + 1.5 s, anchor + 12 s)], clipped to the period."""
    end = max(event_end_ms if event_end_ms is not None else anchor_ms, anchor_ms + MIN_AFTER_MS) + TAIL_MS
    end = min(end, anchor_ms + MAX_AFTER_MS)
    return max(period_start_ms, anchor_ms - BEFORE_MS), min(period_end_ms, end)


def pose_status(reason: str | None, resolved_frames: int) -> dict[str, Any]:
    """Episode pose status from the case_rule_v1 outcome and resolved facing in the window."""
    if reason is None:
        return {"status": "case_eligible", "reason": None}
    if resolved_frames > 0:
        return {"status": "inspectable", "reason": reason}
    return {"status": "unavailable", "reason": reason}


def nearest_observation(observations: Sequence[dict], t: int, tolerance_ms: int = POSE_TOLERANCE_MS) -> dict | None:
    """Nearest 25 Hz observation to a 10 Hz frame within ±tolerance (ties: earlier); never held."""
    best = None
    for obs in observations:
        d = abs(obs["timestamp_ms"] - t)
        if d <= tolerance_ms and (best is None or d < abs(best["timestamp_ms"] - t)):
            best = obs
    return best


def _finite(*values: Any) -> bool:
    """True when every value is a finite int or float (booleans excluded)."""
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values)


def _r(value: Any, digits: int = 3) -> float | None:
    """Round a finite value to `digits`, or `None`."""
    return round(value, digits) if _finite(value) else None


def facing_of(obs: dict | None) -> dict[str, Any]:
    """Measured orientation for one frame (facing_v2 via pose_features_v1), or an explicit missing state."""
    if obs is None:
        return {
            "status": "missing",
            "torso_deg": None,
            "head_deg": None,
            "confidence": None,
            "worst_core_error_cm": None,
            "pose_offset_ms": None,
        }
    resolved = obs.get("facing_status") == "resolved" and _finite(obs.get("torso_facing_deg"))
    return {
        "status": obs.get("facing_status") or "unavailable",
        "torso_deg": _r(obs.get("torso_facing_deg"), 1) if resolved else None,
        "body_axis_deg": _r(obs.get("body_axis_deg"), 1),
        "head_deg": _r(obs.get("head_direction_deg"), 1) if _finite(obs.get("head_direction_deg")) else None,
        "confidence": _r(obs.get("orientation_confidence"), 1),
        "worst_core_error_cm": _r(obs.get("worst_core_error_cm"), 2),
        "pose_offset_ms": obs["timestamp_ms"] - obs["_frame_t"] if "_frame_t" in obs else None,
    }


def focal_series(
    track: Sequence[dict],
    carrier: dict[int, dict],
    pose_obs: Sequence[dict],
    own_goal: tuple[float, float] | None,
    motion: MotionParams = MotionParams(),
    pose: PoseParams = PoseParams(),
    horizons: Sequence[float] = REACH_HORIZONS_S,
    pose_horizon_s: float = POSE_HORIZON_S,
    boundaries: bool = True,
) -> list[dict[str, Any]]:
    """Per-frame model series for the focal defender.

    `track`: kinematics rows `{t, x, y, vx, vy, speed, detected}` (10 Hz, one period);
    `carrier`: same rows keyed by `t`; `pose_obs`: pose_features rows `{timestamp_ms, ...}`.
    """
    out, boundary_states, boundary_index = [], [], []
    for row in track:
        t = row["t"]
        obs = nearest_observation(pose_obs, t)
        facing = facing_of({**obs, "_frame_t": t} if obs else None)
        item: dict[str, Any] = {
            "t": t,
            "x": _r(row["x"]),
            "y": _r(row["y"]),
            "vx": _r(row["vx"]),
            "vy": _r(row["vy"]),
            "speed_mps": _r(row.get("speed")),
            "detected": row.get("detected"),
            "facing": facing,
            "reach_xy": None,
            "reach_pose": None,
            "cover_point": None,
            "t_xy_s": None,
            "t_pose_s": None,
            "drd_s": None,
            "facing_offset_deg": None,
            "distance_to_carrier_m": None,
            "goal_side": None,
            "reach_pose_reason": None,
        }
        c = carrier.get(t)
        has_xy = _finite(row["x"], row["y"])
        has_v = has_xy and _finite(row["vx"], row["vy"])
        if has_xy and c and _finite(c["x"], c["y"]):
            item["distance_to_carrier_m"] = _r(math.hypot(c["x"] - row["x"], c["y"] - row["y"]), 2)
            if own_goal is not None:
                gs = goal_side_indicator((row["x"], row["y"]), (c["x"], c["y"]), own_goal)
                item["goal_side"] = gs.get("is_goal_side")
        if has_v:
            disks = []
            for h in horizons:
                (cx, cy), radius = reachable_disk((row["x"], row["y"]), (row["vx"], row["vy"]), h, motion)
                disks.append({"horizon_s": h, "centre": [_r(cx), _r(cy)], "radius_m": _r(radius)})
            item["reach_xy"] = disks
            if c and _finite(c["x"], c["y"]) and own_goal is not None:
                cover = goal_side_cover_point((c["x"], c["y"]), own_goal, COVER_M)
                item["cover_point"] = [_r(cover[0]), _r(cover[1])]
                result = arrival_time_pose(
                    (row["x"], row["y"]),
                    (row["vx"], row["vy"]),
                    cover,
                    facing["torso_deg"],
                    "additive_turn",
                    motion,
                    pose,
                )
                item["t_xy_s"] = _r(result["t_xy_s"])
                if result["status"] == "available":
                    item.update(
                        t_pose_s=_r(result["t_pose_s"]),
                        drd_s=_r(result["recovery_debt_s"]),
                        facing_offset_deg=_r(result["facing_offset_deg"], 1),
                    )
            if facing["torso_deg"] is not None and boundaries:
                boundary_states.append((row["x"], row["y"], row["vx"], row["vy"], facing["torso_deg"]))
                boundary_index.append(len(out))
            elif facing["torso_deg"] is None:
                item["reach_pose_reason"] = "pose_missing" if facing["status"] == "missing" else "facing_unresolved"
        else:
            item["reach_pose_reason"] = "incomplete_velocity_window"
        out.append(item)
    for k, boundary in zip(boundary_index, pose_reach_boundaries(boundary_states, pose_horizon_s, motion, pose)):
        out[k]["reach_pose"] = {"horizon_s": pose_horizon_s, "boundary": boundary}
    return out


def summarize(focal: Sequence[dict], anchor_t: int) -> dict[str, Any]:
    """Anchor values and window aggregates of the focal series (no smoothing, no filling)."""
    at = min(focal, key=lambda f: (abs(f["t"] - anchor_t), f["t"])) if focal else None
    with_drd = [f for f in focal if f["drd_s"] is not None]
    resolved = [f for f in focal if f["facing"]["torso_deg"] is not None]
    peak = max(with_drd, key=lambda f: (f["drd_s"], -f["t"])) if with_drd else None
    errors = sorted(f["facing"]["worst_core_error_cm"] for f in focal if f["facing"]["worst_core_error_cm"] is not None)
    return {
        "anchor": at,
        "n_frames": len(focal),
        "n_resolved_facing": len(resolved),
        "resolved_share": _r(len(resolved) / len(focal), 3) if focal else None,
        "n_with_pose_model": len(with_drd),
        "drd_mean_s": _r(sum(f["drd_s"] for f in with_drd) / len(with_drd)) if with_drd else None,
        "drd_peak": {"t": peak["t"], "drd_s": peak["drd_s"]} if peak else None,
        "median_worst_core_error_cm": _r(errors[len(errors) // 2], 2) if errors else None,
        "detected_share": _r(sum(1 for f in focal if f["detected"]) / len(focal), 3) if focal else None,
    }


def _name(actor: dict | None) -> str:
    """Short name of an actor, or a neutral placeholder."""
    return (actor or {}).get("short_name") or "the player"


def _s(level: str, text: str) -> dict[str, str]:
    """One narrative sentence with its claim level (`observed`, `derived`, `model`, `status`, ...)."""
    return {"level": level, "text": text}


def key_moments(bundle: dict[str, Any]) -> dict[str, Any]:
    """Times the Studio steps focus on (all within the window, all observed or labelled model)."""
    anchor = bundle["anchor_timestamp_ms"]
    carrier_id = (bundle["actors"].get("carrier") or {}).get("player_id")
    poss = [e for e in bundle["events"] if e["event_type"] == "player_possession"]
    own = next((e for e in poss if e["player_id"] == carrier_id and (e["end_t"] or e["t"]) >= anchor), None)
    reception = own["t"] if own and own["t"] > anchor else None
    passer = next(
        (
            e
            for e in reversed(poss)
            if own and e["end_type"] == "pass" and e["targeted_id"] == carrier_id and (e["end_t"] or e["t"]) <= own["t"]
        ),
        None,
    )
    holder_opts = [
        o
        for o in bundle["options"]
        if o["status"] == "available" and o["t"] >= anchor and o.get("holder_id") == carrier_id
    ]
    any_opts = [o for o in bundle["options"] if o["status"] == "available"]
    options_t = (
        holder_opts[0]["t"]
        if holder_opts
        else (min(any_opts, key=lambda o: abs(o["t"] - anchor))["t"] if any_opts else None)
    )
    peak = bundle["summary"].get("drd_peak")
    w = bundle["window"]
    return {
        "anchor": anchor,
        "reception": reception,
        "pass": {
            "player_id": passer["player_id"],
            "end_t": passer["end_t"],
            "distance_m": passer.get("pass_distance_m"),
        }
        if passer
        else None,
        "options": options_t,
        "peak_orientation": peak["t"] if peak and peak["drd_s"] > 0 else None,
        "outcome": own["end_t"] if own and own["end_t"] is not None and own["end_t"] <= w["end_ms"] else None,
        "window_start": w["start_ms"],
        "window_end": w["end_ms"],
    }


def narrate(bundle: dict[str, Any]) -> dict[str, Any]:
    """Deterministic, claim-safe narrative per step (docs/user-guide.md), with the time each step focuses on."""
    d, c = bundle["actors"]["defender"] or {}, bundle["actors"]["carrier"] or {}
    dn, cn = _name(d), _name(c)
    km = bundle["key_moments"]
    names = {e["player_id"]: e.get("player_name") for e in bundle["events"]}
    focal = {f["t"]: f for f in bundle["focal"]}
    s = bundle["summary"]
    a = s.get("anchor") or {}
    phase = PHASE_LABELS.get(bundle["context"].get("phase_type"))
    subtype = SUBTYPE_LABELS.get(bundle["subtype"] or "other", "engages")
    status = bundle["pose"]["status"]
    pose_experiment = (bundle.get("model") or {}).get("pose_experiment") or {}
    nxt = bundle.get("next_action") or {}
    carrier_speed = bundle["context"].get("carrier_speed_mps")
    when = f"{bundle['clock']} ({period_label(bundle['period'])})"

    observe = [
        _s(
            "observed",
            f"{dn} ({d.get('team_short')}) {subtype} {cn} at {when}"
            + (f", during a {c.get('team_short')} {phase}." if phase else "."),
        )
    ]
    if km["reception"] is not None:
        passer = km.get("pass")
        by = f"{names.get(passer['player_id']) or 'a teammate'}'s " if passer else "the "
        dist = f"{passer['distance_m']:.0f} m " if passer and passer.get("distance_m") else ""
        observe.append(
            _s(
                "observed",
                f"The ball is still travelling to {cn} at that moment; {by}{dist}pass is received at "
                f"{clock_label(km['reception'])}.",
            )
        )
    facts = []
    if a.get("distance_to_carrier_m") is not None:
        facts.append(f"{a['distance_to_carrier_m']:.1f} m apart")
    if a.get("speed_mps") is not None:
        facts.append(f"{dn} moving at {a['speed_mps']:.1f} m/s")
    if carrier_speed is not None:
        facts.append(f"{cn} at {carrier_speed:.1f} m/s")
    if facts:
        observe.append(_s("observed", "At the engagement they are " + ", ".join(facts) + "."))
    if bundle["context"].get("distance_to_goal_m") is not None:
        observe.append(
            _s(
                "observed",
                f"{cn} is {bundle['context']['distance_to_goal_m']:.0f} m from the goal "
                f"{d.get('team_short') or 'the defending team'} defends.",
            )
        )

    understand = []
    if a.get("cover_point") is not None:
        side = {True: "goal-side of", False: "not goal-side of", None: "level with"}[a.get("goal_side")]
        understand.append(
            _s(
                "derived",
                f"The goal-side cover point is {COVER_M:.0f} m from {cn} toward the goal "
                f"{d.get('team_short')} defends. At the engagement {dn} is {side} {cn}.",
            )
        )
    if a.get("t_xy_s") is not None and math.isfinite(a["t_xy_s"]):
        understand.append(
            _s(
                "model",
                f"Tracking-only, {dn} needs an estimated {a['t_xy_s']:.2f} s to reach that point " f"(reach_xy_v1).",
            )
        )
    opts = next((o for o in bundle["options"] if o["t"] == km["options"]), None)
    if opts:
        feasible = sum(1 for o in opts["options"] if o["feasible"])
        understand.append(
            _s(
                "model",
                f"At {clock_label(opts['t'])}, with {opts['holder_name']} on the ball, {feasible} of "
                f"{len(opts['options'])} teammates are model-feasible passing options "
                f"(opportunities_v1, from positions and velocities; not the player's intentions).",
            )
        )
    else:
        understand.append(
            _s(
                "status",
                "No player holds the ball at a sampled instant of this episode, so no passing options " "are computed.",
            )
        )
    held = [o for o in bundle["options"] if o["status"] == "available" and o.get("holder_id") == c.get("player_id")]
    if len(held) >= 2:
        counts = [(o["t"], sum(1 for x in o["options"] if x["feasible"])) for o in held]
        first, low = counts[0], min(counts, key=lambda kv: (kv[1], kv[0]))
        if low[1] < first[1]:
            understand.append(
                _s(
                    "model",
                    f"While {cn} has the ball, model-feasible options go from {first[1]} at "
                    f"{clock_label(first[0])} to {low[1]} at {clock_label(low[0])}.",
                )
            )

    compare = []
    if a.get("drd_s") is not None:
        f = a["facing"]
        compare.append(
            _s(
                "estimated",
                f"At the engagement, measured torso facing is {a['facing_offset_deg']:.0f}° from the "
                f"direction to the cover point (facing_v2, confidence {f['confidence']:.0f}%, worst "
                f"core-joint p90 error {f['worst_core_error_cm']:.1f} cm).",
            )
        )
        if a["drd_s"] > 0:
            compare.append(
                _s(
                    "model",
                    f"With orientation the estimate becomes {a['t_pose_s']:.2f} s: +{a['drd_s']:.2f} s "
                    f"compared with tracking only (reach_pose_v1, additive turn).",
                )
            )
        else:
            compare.append(
                _s(
                    "model",
                    f"That is within the model's {PoseParams().free_angle_deg:.0f}° free-turn angle, so it "
                    f"adds no turn time: {a['t_pose_s']:.2f} s either way.",
                )
            )
    elif status != "unavailable":
        compare.append(
            _s(
                "status",
                f"No resolved facing for {dn} at the engagement frame itself; the timeline marks the "
                f"frames where it is resolved.",
            )
        )
    peak = focal.get(km["peak_orientation"]) if km["peak_orientation"] is not None else None
    if peak and peak is not s.get("anchor"):
        compare.append(
            _s(
                "model",
                f"The largest orientation effect in this episode is at {clock_label(peak['t'])}: torso "
                f"{peak['facing_offset_deg']:.0f}° from the cover-point direction, {peak['t_xy_s']:.2f} s "
                f"tracking-only vs {peak['t_pose_s']:.2f} s with orientation (+{peak['drd_s']:.2f} s). "
                f"It is the maximum within this episode, chosen to illustrate the model.",
            )
        )
    if s.get("drd_mean_s") is not None:
        compare.append(
            _s(
                "model",
                f"Over the {s['n_with_pose_model']} of {s['n_frames']} frames with resolved facing, "
                f"orientation adds {s['drd_mean_s']:.2f} s on average.",
            )
        )
    if status == "unavailable":
        compare.append(
            _s(
                "status",
                f"No measured pose with resolved facing is available for {dn} in this episode "
                f"({(bundle['pose']['reason'] or 'pose missing').replace('_', ' ')}), so body "
                f"orientation cannot be compared here.",
            )
        )
        compare.append(
            _s(
                "status",
                "What tracking still shows: distance, speeds, the tracking-only reachable region, the "
                "time to the goal-side cover point and the passing options of the player on the ball.",
            )
        )
    elif pose_experiment.get("status") == "evidence_recorded":
        compare.append(
            _s(
                "status",
                "reach_pose_v1 turn parameters are uncalibrated. Pre-registered pose ablation: "
                f"{pose_experiment['summary']}. This episode illustrates how the model uses body "
                "orientation and is not evidence that pose improves prediction.",
            )
        )
    else:
        compare.append(
            _s(
                "status",
                "reach_pose_v1 turn parameters are uncalibrated and the pre-registered pose ablation has "
                "not run: this shows how the model uses body orientation, not evidence that pose "
                "improves prediction.",
            )
        )
    if status == "inspectable":
        gate = bundle["pose"]
        detail = (
            f" ({gate['worst_core_error_cm']:.2f} cm > {CaseRule().max_worst_core_error_cm:.0f} cm)"
            if gate.get("worst_core_error_cm") is not None and gate["reason"] == "pose_uncertainty_above_threshold"
            else ""
        )
        compare.append(
            _s(
                "status",
                f"Inspection only: the engagement does not meet the pre-declared case-study gate "
                f"(case_rule_v1: {gate['reason'].replace('_', ' ')}{detail}).",
            )
        )

    explain = []
    focus = peak or (a if a.get("drd_s") else None)
    carrier_at = {r["t"]: r for r in bundle.get("carrier_track", [])}
    focus_speed = (carrier_at.get(focus["t"]) or {}).get("speed_mps") if focus else None
    if focus and focus.get("drd_s") and focus_speed:
        explain.append(
            _s(
                "model",
                f"In the {focus['drd_s']:.2f} s the model attributes to {dn}'s orientation at "
                f"{clock_label(focus['t'])}, {cn} covers about {focus_speed * focus['drd_s']:.1f} m at "
                f"{cn}'s speed then ({focus_speed:.1f} m/s).",
            )
        )
    if a.get("t_xy_s") is not None and math.isfinite(a["t_xy_s"]) and carrier_speed:
        explain.append(
            _s(
                "model",
                f"In the {a['t_xy_s']:.2f} s the tracking-only model gives {dn} to reach the cover point, "
                f"{cn} covers about {carrier_speed * a['t_xy_s']:.1f} m at the engagement speed.",
            )
        )
    explain.append(
        _s(
            "context",
            "Time to a goal-side cover position is one way to describe defensive cover; this episode "
            "shows where measured body orientation enters that estimate, and by how much.",
        )
    )
    if nxt.get("text"):
        explain.append(_s("observed", "What happened next: " + nxt["text"]))
    explain.append(
        _s(
            "status",
            {
                "case_eligible": "Research status: eligible case study under case_rule_v1; the pose model "
                "itself remains EXPERIMENTAL.",
                "inspectable": "Research status: inspection only; no pose claim.",
                "unavailable": "Research status: tracking-only description; no pose claim.",
            }[status],
        )
    )
    compare_t = km["peak_orientation"] if km["peak_orientation"] is not None else km["anchor"]
    return {
        "observe": {
            "question": "What happened on the pitch?",
            "sentences": observe,
            "focus_t": km["anchor"],
            "play_from": km["window_start"],
        },
        "understand": {
            "question": "What constraint did the defender face?",
            "sentences": understand,
            "focus_t": km["options"] if km["options"] is not None else km["anchor"],
        },
        "compare": {
            "question": (
                f"What can tracking alone say about {dn}'s cover?"
                if status == "unavailable"
                else f"What does {dn}'s body orientation change in the model?"
            ),
            "sentences": compare,
            "focus_t": compare_t,
        },
        "explain": {
            "question": "Why might it matter, and how far can we trust it?",
            "sentences": explain,
            "focus_t": km["outcome"] if km["outcome"] is not None else km["window_end"],
        },
        "evidence": {
            "question": "Where does each value come from?",
            "focus_t": km["anchor"],
            "sentences": [
                _s(
                    "status",
                    "Every value is labelled observed (tracking/events), estimated (pose-derived) or model "
                    "(reachability/options), with its version.",
                )
            ],
        },
    }


def ball_holder(events: Sequence[dict], t: int, tracking_holder: int | None) -> tuple[int | None, str | None]:
    """Player in possession at `t` and where that fact comes from.

    A Dynamic Events `player_possession` interval (SOURCE) containing `t`, else the
    tracking possession player (SOURCE, sparse), else None (e.g. ball in flight).
    """
    for e in events:
        if e["event_type"] == "player_possession" and e["end_t"] is not None and e["t"] <= t <= e["end_t"]:
            return int(e["player_id"]), "dynamic_events_possession"
    if tracking_holder is not None:
        return int(tracking_holder), "tracking_possession"
    return None, None


def next_action_text(
    events: Sequence[dict], carrier_id: int | None, anchor_t: int, names: dict[int, str]
) -> dict[str, Any]:
    """Observed outcome: the carrier's possession spanning/after the anchor, then the next possession."""
    poss = [e for e in events if e["event_type"] == "player_possession"]
    own = next((e for e in poss if e["player_id"] == carrier_id and (e["end_t"] or e["t"]) >= anchor_t), None)
    out: dict[str, Any] = {"text": None, "carrier_possession": None, "next_possession": None}
    if own is None:
        return out
    end_type = own.get("end_type") or "unknown"
    out["carrier_possession"] = {"event_id": own["event_id"], "end_t": own["end_t"], "end_type": end_type}
    ending = END_LABELS.get(end_type, end_type.replace("_", " "))
    text = f"{names.get(carrier_id, 'The carrier')}'s possession ends in {ending}"
    if own["end_t"] is not None:
        delay_s = max(0.0, (own["end_t"] - anchor_t) / 1000)
        text += f" at {clock_label(own['end_t'])}, {delay_s:.1f} s after the engagement began"
    if end_type == "pass" and own.get("pass_outcome"):
        target = names.get(own.get("targeted_id"))
        text += f" ({own['pass_outcome']}{' to ' + target if target else ''})"
    nxt = next((e for e in poss if e["t"] > (own["end_t"] or own["t"]) and e["player_id"] != carrier_id), None)
    if nxt:
        out["next_possession"] = {"event_id": nxt["event_id"], "t": nxt["t"], "player_id": nxt["player_id"]}
        text += f"; the next possession is {names.get(nxt['player_id'], 'another player')}'s at {clock_label(nxt['t'])}"
    out["text"] = text + "."
    return out


# --------------------------------------------------------------------------- store access


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[dict[str, Any]]:
    """Run a query and return the rows as dictionaries."""
    cursor = con.execute(sql, params or [])
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _store_key() -> tuple[str, int]:
    """Store path and modification time, used to invalidate caches when the store is rebuilt."""
    path = database_path()
    return str(path), path.stat().st_mtime_ns if path.exists() else 0


def _materialized(con: duckdb.DuckDBPyConnection, match_id: int) -> set[str]:
    """Derived tables materialized for the match at their current metric versions."""
    return {
        e["table_name"]
        for e in derived_store.catalog(con, match_id=match_id)
        if derived_store.TABLES.get(e["table_name"])
        and e["metric_version"] == derived_store.TABLES[e["table_name"]].metric_version
    }


def _raw(text: str | None) -> dict:
    """Parse a stored raw JSON object; empty dict if missing or invalid."""
    try:
        parsed = json.loads(text) if text else {}
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _is_number(value: Any) -> bool:
    """True if the value converts to a finite float."""
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _truthy(value: Any) -> bool | None:
    """SkillCorner boolean column as `True`/`False`, or `None` when empty."""
    if value in (None, ""):
        return None
    return str(value).lower() in ("true", "1")


def _players(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[int, dict]:
    """Players of a match with their team attributes, keyed by player id."""
    rows = _rows(
        con,
        """SELECT p.player_id, p.team_id, p.number, p.short_name, p.first_name, p.last_name,
                                p.position_name, t.side, t.short_name AS team_short, t.name AS team_name, t.acronym,
                                t.jersey_color, t.number_color
                         FROM players p JOIN teams t ON t.match_id = p.match_id AND t.team_id = p.team_id
                         WHERE p.match_id = ?""",
        [match_id],
    )
    for r in rows:
        r["short_name"] = (
            r["short_name"] or f"{r['first_name'] or ''} {r['last_name'] or ''}".strip() or str(r["player_id"])
        )
    return {int(r["player_id"]): r for r in rows}


def _actor(players: dict[int, dict], player_id: int | None) -> dict | None:
    """Public description of one player for an episode (name, number, team, colours), or `None`."""
    p = players.get(player_id) if player_id is not None else None
    if p is None:
        return None
    return {
        k: p[k]
        for k in (
            "player_id",
            "team_id",
            "number",
            "short_name",
            "first_name",
            "last_name",
            "position_name",
            "side",
            "team_short",
            "acronym",
            "jersey_color",
            "number_color",
        )
    }


def _candidates(con: duckdb.DuckDBPyConnection, match_id: int) -> list[dict[str, Any]]:
    """Engagement candidates of a match (case_rule_v1 rows), cached per store version."""
    return _cached_candidates(*_store_key(), match_id, con)


_CANDIDATE_CACHE: dict[tuple, list[dict[str, Any]]] = {}


def _cached_candidates(path: str, mtime: int, match_id: int, con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    """Candidates with end time, raw event and case-rule exclusion reason, cached by store key."""
    key = (path, mtime, match_id)
    if key not in _CANDIDATE_CACHE:
        rows = case_candidates(con, match_id, CaseRule())
        events = {
            r["event_id"]: r
            for r in _rows(
                con,
                """SELECT event_id, end_timestamp_ms, raw_json FROM dynamic_events
                                                          WHERE match_id = ? AND event_type = 'on_ball_engagement'""",
                [match_id],
            )
        }
        for row in rows:
            ev = events.get(row["event_id"], {})
            row["end_timestamp_ms"] = ev.get("end_timestamp_ms")
            row["raw"] = _raw(ev.get("raw_json"))
            row["exclusion_reason"] = exclusion_reason(row, CaseRule())
        _CANDIDATE_CACHE.clear()
        _CANDIDATE_CACHE[key] = rows
    return _CANDIDATE_CACHE[key]


def list_episodes(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[str, Any]:
    """Episode library for one match: every engagement anchor with its pose status (episode_list_v1)."""
    base = {
        "schema_version": "1.1",
        "episode_list_version": EPISODE_LIST_VERSION,
        "match_id": match_id,
        "lineage": "DERIVED",
        "rule": {"source": "on_ball_engagement / engagement_start_m3p3", "case_rule": CASE_RULE_VERSION},
    }
    missing = [t for t in ("event_window", "player_kinematics_10hz") if t not in _materialized(con, match_id)]
    if missing:
        return {
            **base,
            "status": "unavailable",
            "reason": f"derived tables not materialized: {', '.join(missing)}",
            "episodes": [],
            "funnel": {},
        }
    players = _players(con, match_id)
    rows = _candidates(con, match_id)
    resolved = dict(
        con.execute(
            """SELECT ew.event_id, COUNT(*) FROM event_window ew
        JOIN dynamic_events de ON de.match_id = ew.match_id AND de.event_id = ew.event_id
        JOIN pose_features_25hz pf ON pf.match_id = ew.match_id AND pf.period = ew.period
            AND pf.player_id = ew.player_id
         AND pf.metric_version = ? AND pf.facing_status = 'resolved'
         AND pf.timestamp_ms BETWEEN ew.anchor_timestamp_ms - ?
             AND LEAST(GREATEST(COALESCE(de.end_timestamp_ms, ew.anchor_timestamp_ms), ew.anchor_timestamp_ms + ?) + ?,
                       ew.anchor_timestamp_ms + ?)
        WHERE ew.match_id = ? AND ew.selection_rule = 'engagement_start_m3p3' AND ew.metric_version = ?
        GROUP BY 1""",
            [FEATURES_VERSION, BEFORE_MS, MIN_AFTER_MS, TAIL_MS, MAX_AFTER_MS, match_id, EVENT_WINDOWS_VERSION],
        ).fetchall()
    )
    episodes, funnel = [], {}
    for row in rows:
        reason = row["exclusion_reason"]
        funnel[reason or "eligible"] = funnel.get(reason or "eligible", 0) + 1
        ps = pose_status(reason, resolved.get(row["event_id"], 0))
        raw = row["raw"]
        distance = (
            math.hypot(row["e_x"] - row["c_x"], row["e_y"] - row["c_y"])
            if _finite(row["e_x"], row["c_x"], row["e_y"], row["c_y"])
            else None
        )
        episodes.append(
            {
                "episode_id": row["event_id"],
                "event_id": row["event_id"],
                "period": row["period"],
                "anchor_timestamp_ms": row["anchor_timestamp_ms"],
                "anchor_clock_ms": row["anchor_clock_ms"],
                "clock": clock_label(row["anchor_timestamp_ms"]),
                "period_label": period_label(row["period"]),
                "subtype": row["event_subtype"],
                "defender": _actor(players, row["engager_id"]),
                "carrier": _actor(players, row["carrier_id"]),
                "distance_m": _r(distance, 2),
                "pose": {
                    **ps,
                    "worst_core_error_cm": _r(row.get("worst_core_error_cm"), 2),
                    "orientation_confidence": _r(row.get("orientation_confidence"), 1),
                },
                "outcome": {
                    "end_type": raw.get("end_type"),
                    "lead_to_shot": _truthy(raw.get("lead_to_shot")),
                    "lead_to_goal": _truthy(raw.get("lead_to_goal")),
                },
                "phase_type": raw.get("team_in_possession_phase_type"),
            }
        )
    return {**base, "status": "available", "funnel": dict(sorted(funnel.items())), "episodes": episodes}


def _held_out_coverage(match_id: int, root: Path = ROOT) -> dict[str, Any] | None:
    """Held-out 1 s coverage of reach_xy_v1 for the match, from the committed evidence run (or `None`)."""
    found = load_evidence_run(root / "outputs" / "experiments" / "exp_20261010_reachability_xy_baseline_v02")
    if found is None:
        return None
    run, metrics = found
    fold = next((f for f in metrics.get("folds", []) if f.get("held_out_match") == match_id), None)
    if not fold:
        return None
    h = fold["by_horizon"]["1000"]
    return {
        "experiment_id": run.get("experiment_id"),
        "horizon_s": 1.0,
        "coverage": _r(h["R_coverage"]["value"], 4),
        "coverage_ci95": [_r(v, 4) for v in h["R_coverage"]["ci95"]],
        "median_error_m": _r(h["M2"]["median"], 3),
        "n": h["M2"]["n"],
        "split": "leave-one-match-out",
        "git_commit": run.get("git_commit"),
    }


def _events(con: duckdb.DuckDBPyConnection, match_id: int, period: int, start: int, end: int) -> list[dict[str, Any]]:
    """Dynamic Events of the period that overlap [`start`, `end`], with their key raw fields."""
    rows = _rows(
        con,
        """SELECT event_id, event_type, event_subtype, player_id, team_id, timestamp_ms, end_timestamp_ms, raw_json
                         FROM dynamic_events WHERE match_id = ? AND period = ? AND event_type <> 'passing_option'
                           AND timestamp_ms IS NOT NULL AND timestamp_ms <= ?
                               AND COALESCE(end_timestamp_ms, timestamp_ms) >= ?
                         ORDER BY timestamp_ms, event_id""",
        [match_id, period, end, start],
    )
    out = []
    for r in rows:
        raw = _raw(r["raw_json"])
        targeted = raw.get("player_targeted_id")
        out.append(
            {
                "event_id": r["event_id"],
                "event_type": r["event_type"],
                "subtype": r["event_subtype"],
                "player_id": r["player_id"],
                "team_id": r["team_id"],
                "t": r["timestamp_ms"],
                "end_t": r["end_timestamp_ms"],
                "end_type": raw.get("end_type") or None,
                "pass_outcome": raw.get("pass_outcome") or None,
                "targeted_id": int(targeted) if str(targeted or "").isdigit() else None,
                "lead_to_shot": _truthy(raw.get("lead_to_shot")),
                "pass_distance_m": _r(float(raw["pass_distance"]), 1) if _is_number(raw.get("pass_distance")) else None,
                "lineage": "SOURCE",
            }
        )
    return out


def build_episode(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    episode_id: str,
    settings: dict = SETTINGS,
    root: Path = ROOT,
    light: bool = False,
) -> dict[str, Any]:
    """Full episode_v1 bundle (docs/user-guide.md). KeyError when the episode does not exist.

    `light=True` (Insights previews) skips pose boundaries, passing options and the narrative.
    """
    key = (*_store_key(), match_id, episode_id, light)
    if key in _BUNDLE_CACHE:
        return _BUNDLE_CACHE[key]
    cached = _disk_read(key)
    if cached is not None:
        _BUNDLE_CACHE[key] = cached
        return cached
    listing = list_episodes(con, match_id)
    if listing["status"] != "available":
        return {
            "schema_version": "1.1",
            "episode_version": EPISODE_VERSION,
            "match_id": match_id,
            "episode_id": episode_id,
            "status": "unavailable",
            "reason": listing["reason"],
        }
    row = next((r for r in _candidates(con, match_id) if r["event_id"] == episode_id), None)
    item = next((e for e in listing["episodes"] if e["episode_id"] == episode_id), None)
    if row is None or item is None:
        raise KeyError(f"Episode {episode_id} not found for match {match_id}")
    period = int(row["period"])
    clocks = period_clocks(con, match_id)
    pc = next(c for c in clocks if c.period == period)
    start, end = episode_window(
        int(row["anchor_timestamp_ms"]), row["end_timestamp_ms"], pc.start_timestamp_ms, pc.end_timestamp_ms
    )
    players = _players(con, match_id)
    defender_id, carrier_id = int(row["engager_id"]), row["carrier_id"]
    home_side = _home_team_side(con, match_id)
    pitch = con.execute("SELECT pitch_length, pitch_width FROM matches WHERE match_id = ?", [match_id]).fetchone()
    pitch_length, pitch_width = float(pitch[0]), float(pitch[1])
    defender = _actor(players, defender_id)
    carrier = _actor(players, carrier_id)
    defender_attack = team_attacking_side(defender["side"], period, home_side)
    goal = own_goal_xy(defender_attack, pitch_length)
    motion = motion_from_settings(settings)

    # SOURCE frames (10 Hz) for the whole window.
    frames: dict[int, dict] = {}
    for t, frame, bx, by, bz, bdet, pgroup, ppid in con.execute(
        """SELECT timestamp_ms, frame, x, y, z, is_detected, possession_group, possession_player_id FROM tracking_ball
               WHERE match_id = ? AND period = ? AND timestamp_ms BETWEEN ? AND ? ORDER BY timestamp_ms""",
        [match_id, period, start, end],
    ).fetchall():
        frames[int(t)] = {
            "t": int(t),
            "clock_ms": to_clock(period, int(t), clocks),
            "frame": frame,
            "ball": None
            if bx is None or by is None
            else {"x": _r(bx, 2), "y": _r(by, 2), "z": _r(bz, 2), "detected": bdet},
            "possession": {"group": pgroup, "player_id": ppid},
            "players": [],
        }
    kin = _rows(
        con,
        """SELECT player_id, timestamp_ms AS t, x_m AS x, y_m AS y, vx_mps AS vx, vy_mps AS vy,
                               speed_mps AS speed, is_detected AS detected
                        FROM player_kinematics_10hz WHERE match_id = ? AND period = ? AND metric_version = ?
                          AND timestamp_ms BETWEEN ? AND ? ORDER BY timestamp_ms, player_id""",
        [match_id, period, KINEMATICS_VERSION, start, end],
    )
    by_player: dict[int, dict[int, dict]] = {}
    for k in kin:
        by_player.setdefault(int(k["player_id"]), {})[int(k["t"])] = k
        f = frames.get(int(k["t"]))
        if f is not None and _finite(k["x"], k["y"]):
            f["players"].append([int(k["player_id"]), _r(k["x"], 2), _r(k["y"], 2), bool(k["detected"])])

    pose_rows = _rows(
        con,
        """SELECT player_id, timestamp_ms, facing_status, torso_facing_deg, body_axis_deg,
                                     head_direction_deg, orientation_confidence, worst_core_error_cm, pose_present
                              FROM pose_features_25hz WHERE match_id = ? AND period = ? AND metric_version = ?
                                AND player_id IN (?, ?) AND timestamp_ms BETWEEN ? AND ?
                              ORDER BY timestamp_ms, source_observation""",
        [
            match_id,
            period,
            FEATURES_VERSION,
            defender_id,
            carrier_id or -1,
            start - POSE_TOLERANCE_MS,
            end + POSE_TOLERANCE_MS,
        ],
    )
    pose_by = {
        pid: [p for p in pose_rows if p["player_id"] == pid and p["pose_present"]] for pid in (defender_id, carrier_id)
    }
    track = [by_player.get(defender_id, {})[t] for t in sorted(by_player.get(defender_id, {}))]
    carrier_kin = by_player.get(carrier_id, {}) if carrier_id is not None else {}
    focal = focal_series(track, carrier_kin, pose_by[defender_id], goal, motion, boundaries=not light)
    carrier_track = []
    for t in sorted(carrier_kin):
        k = carrier_kin[t]
        obs = nearest_observation(pose_by.get(carrier_id) or [], t)
        carrier_track.append(
            {
                "t": t,
                "x": _r(k["x"]),
                "y": _r(k["y"]),
                "speed_mps": _r(k["speed"]),
                "detected": k["detected"],
                "facing": facing_of({**obs, "_frame_t": t} if obs else None),
            }
        )

    names = {pid: p["short_name"] for pid, p in players.items()}
    events = _events(con, match_id, period, start, end + NEXT_EVENTS_MS)
    for e in events:
        e["player_name"] = names.get(e["player_id"])
        e["target_name"] = names.get(e["targeted_id"]) if e["targeted_id"] else None

    # Passing options of the player in possession (in-possession team), every 0.5 s, evaluated in one batch.
    options, cases, slots = [], [], []
    for t in sorted(frames):
        if light or (t - start) % OPTIONS_STEP_MS:
            continue
        holder, holder_source = ball_holder(events, t, frames[t]["possession"]["player_id"])
        entry: dict[str, Any] = {"t": t, "status": "unavailable", "options": [], "holder_source": holder_source}
        options.append(entry)
        holder_state = by_player.get(int(holder), {}).get(t) if holder is not None else None
        if holder is None or holder_state is None or not _finite(holder_state["x"], holder_state["y"]):
            entry["reason"] = "no_ball_holder"
            continue
        holder_team = players.get(int(holder), {}).get("team_id")
        side = players.get(int(holder), {}).get("side")
        sign = attack_sign(team_attacking_side(side, period, home_side))
        if sign is None:
            entry["reason"] = "attack_direction_unknown"
            continue

        def state(pid: int, t: int = t) -> PlayerState | None:
            """Tracked state of player `pid` at instant `t`, or `None` when the position is missing."""
            k = by_player.get(pid, {}).get(t)
            if k is None or not _finite(k["x"], k["y"]):
                return None
            v = (k["vx"], k["vy"]) if _finite(k["vx"], k["vy"]) else None
            return PlayerState(pid, (k["x"], k["y"]), v)

        mates = [s for pid, p in players.items() if p["team_id"] == holder_team and (s := state(pid))]
        opps = [s for pid, p in players.items() if p["team_id"] != holder_team and (s := state(pid))]
        cases.append((state(int(holder)), mates, opps, sign))
        slots.append((entry, int(holder)))
    for (entry, holder), opts in zip(slots, passing_options_many(cases, pitch_length, motion, BallParams())):
        entry.update(
            status="available",
            holder_id=holder,
            holder_name=names.get(holder),
            options=[
                {
                    "receiver_id": o["receiver_id"],
                    "target_xy": [_r(o["target_xy"][0], 2), _r(o["target_xy"][1], 2)],
                    "feasible": o["feasible"],
                    "line_margin_s": _r(o["line_margin_s"]),
                    "receiver_advantage_s": _r(o["receiver_advantage_s"]),
                    "value_gain": _r(o["value_gain"], 4),
                    "distance_m": _r(o["distance_m"], 1),
                }
                for o in opts
            ],
        )
    anchor_t = int(row["anchor_timestamp_ms"])
    anchor_opts = min((o for o in options), key=lambda o: (abs(o["t"] - anchor_t), o["t"]), default=None)
    anchor_options = None
    if anchor_opts is not None:
        feasible = [o for o in anchor_opts["options"] if o["feasible"]]
        anchor_options = {
            "t": anchor_opts["t"],
            "status": anchor_opts["status"],
            "holder_name": anchor_opts.get("holder_name"),
            "n_options": len(anchor_opts["options"]),
            "n_feasible": len(feasible),
        }

    next_action = next_action_text(events, carrier_id, anchor_t, names)
    summary = summarize(focal, anchor_t)
    carrier_anchor = carrier_kin.get(min(carrier_kin, key=lambda t: abs(t - anchor_t))) if carrier_kin else None
    distance_to_goal = (
        math.hypot(carrier_anchor["x"] - goal[0], carrier_anchor["y"] - goal[1])
        if carrier_anchor and goal and _finite(carrier_anchor["x"], carrier_anchor["y"])
        else None
    )
    status = item["pose"]
    teams = _rows(
        con,
        (
            "SELECT team_id, side, name, short_name, acronym, jersey_color, number_color FROM teams WHERE match_id = ? "
            "ORDER BY side"
        ),
        [match_id],
    )
    bundle: dict[str, Any] = {
        "schema_version": "1.1",
        "episode_version": EPISODE_VERSION,
        "status": "available",
        "lineage": "EXPERIMENTAL",
        "match_id": match_id,
        "episode_id": episode_id,
        "event_id": episode_id,
        "period": period,
        "period_label": period_label(period),
        "subtype": row["event_subtype"],
        "clock": clock_label(anchor_t),
        "anchor_timestamp_ms": anchor_t,
        "anchor_clock_ms": to_clock(period, anchor_t, clocks),
        "event_end_timestamp_ms": row["end_timestamp_ms"],
        "window": {
            "start_ms": start,
            "end_ms": end,
            "start_clock_ms": to_clock(period, start, clocks),
            "end_clock_ms": to_clock(period, end, clocks),
            "rule": "[anchor-3s, min(max(end, anchor+3s)+1.5s, anchor+12s)]",
        },
        "pitch": {"length_m": pitch_length, "width_m": pitch_width},
        "actors": {
            "defender": defender,
            "carrier": carrier,
            "teams": teams,
            "defender_attacking_side": defender_attack,
            "defended_goal_xy": list(goal) if goal else None,
        },
        "context": {
            "phase_type": row["raw"].get("team_in_possession_phase_type"),
            "carrier_speed_mps": _r(carrier_anchor["speed"], 2) if carrier_anchor else None,
            "distance_to_goal_m": _r(distance_to_goal, 1),
            "engagement_end_type": row["raw"].get("end_type") or None,
            "pressing_chain": _truthy(row["raw"].get("pressing_chain")),
        },
        "pose": status,
        "frames": [frames[t] for t in sorted(frames)],
        "players": {
            str(pid): {
                "team_id": players[pid]["team_id"],
                "number": players[pid]["number"],
                "short_name": players[pid]["short_name"],
                "side": players[pid]["side"],
            }
            for pid in sorted(by_player)
            if pid in players
        },
        "focal": focal,
        "carrier_track": carrier_track,
        "options": options,
        "anchor_options": anchor_options,
        "events": events,
        "next_action": next_action,
        "summary": summary,
        "quality": {
            "pose_source": _pose_source(con, match_id)["status"] if pose_rows else "none_in_window",
            "facing_resolved_share": summary["resolved_share"],
            "median_worst_core_error_cm": summary["median_worst_core_error_cm"],
            "defender_detected_share": summary["detected_share"],
            "pose_tolerance_ms": POSE_TOLERANCE_MS,
            "case_rule": {
                "version": CASE_RULE_VERSION,
                "outcome": status["reason"] or "eligible",
                "max_worst_core_error_cm": CaseRule().max_worst_core_error_cm,
                "min_orientation_confidence": CaseRule().min_orientation_confidence,
            },
            "reach_xy_held_out": _held_out_coverage(match_id, root),
        },
        "model": {
            "versions": {
                "episode": EPISODE_VERSION,
                "reach_xy": REACH_XY_VERSION,
                "reach_pose": REACH_POSE_VERSION,
                "facing": "facing_v2",
                "pose_features": FEATURES_VERSION,
                "kinematics": KINEMATICS_VERSION,
                "tactical_metrics": METRICS_VERSION,
                "opportunities": "opportunities_v1",
                "event_windows": EVENT_WINDOWS_VERSION,
            },
            "params": {
                "motion": vars(motion) if hasattr(motion, "__dict__") else motion.__dict__,
                "pose": PoseParams().__dict__,
                "pose_variant": "additive_turn",
                "cover_m": COVER_M,
                "reach_horizons_s": list(REACH_HORIZONS_S),
                "pose_horizon_s": POSE_HORIZON_S,
                "options_step_ms": OPTIONS_STEP_MS,
                "calibrated_horizon_s": 1.0,
                "pose_calibrated": False,
            },
            "pose_experiment": pose_experiment_status(root),
        },
        "limitations": list(LIMITATIONS),
    }
    bundle["key_moments"] = key_moments(bundle)
    if not light:
        bundle["narrative"] = narrate(bundle)
    bundle["cache"] = {"code_fingerprint": code_fingerprint(), "store_mtime_ns": key[1]}
    bundle = json.loads(json.dumps(bundle, default=str))  # identical shape from memory and disk
    _BUNDLE_CACHE[key] = bundle
    _disk_write(key, bundle)
    while len(_BUNDLE_CACHE) > 24:
        _BUNDLE_CACHE.pop(next(iter(_BUNDLE_CACHE)))
    return bundle


_BUNDLE_CACHE: dict[tuple, dict[str, Any]] = {}
CACHE_DIR = ROOT / "data" / "cache" / "episodes"
_CODE_MODULES = (
    "match/episodes",
    "space/reachability",
    "space/opportunities",
    "space/tactical_metrics",
    "body/orientation",
    "body/pose_features",
    "space/interception",
    "space/kinematics",
    "body/metrics",
    "match/reports",
)


@lru_cache(maxsize=1)
def code_fingerprint() -> str:
    """Hash of the analytical modules and research settings that shape a bundle (cache invalidation).

    Computed once per process, i.e. from the code that is actually loaded: a server started
    before an edit keeps its own fingerprint and never writes stale bundles under a new one.
    """
    digest = hashlib.sha256(EPISODE_VERSION.encode())
    here = Path(__file__).resolve().parents[1]
    for name in _CODE_MODULES:
        digest.update((here / f"{name}.py").read_bytes())
    digest.update(json.dumps(SETTINGS.get("research", {}), sort_keys=True, default=str).encode())
    return digest.hexdigest()[:16]


def _disk_path(key: tuple) -> Path:
    """Cache file of an episode bundle, keyed by store version and code fingerprint."""
    path, mtime, match_id, episode_id, light = key
    store = hashlib.sha256(f"{path}:{mtime}".encode()).hexdigest()[:12]
    safe = "".join(ch for ch in str(episode_id) if ch.isalnum() or ch in "_-")
    return CACHE_DIR / str(int(match_id)) / f"{safe}{'_light' if light else ''}_{store}_{code_fingerprint()}.json"


def _disk_read(key: tuple) -> dict[str, Any] | None:
    """Cached episode bundle from disk, or `None` if absent or unreadable."""
    try:
        return json.loads(_disk_path(key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _disk_write(key: tuple, bundle: dict[str, Any]) -> None:
    """Disposable cache under data/cache (gitignored); written atomically, failures ignored."""
    target = _disk_path(key)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(bundle, separators=(",", ":"), default=str), encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        pass


def episode_pose(con: duckdb.DuckDBPyConnection, match_id: int, episode_id: str, player_id: int) -> dict[str, Any]:
    """Measured skeletons of one player inside the episode window (3D inspector; never interpolated)."""
    from pose2pitch.data.pose_playback import pose_window

    row = next((r for r in _candidates(con, match_id) if r["event_id"] == episode_id), None)
    if row is None:
        raise KeyError(f"Episode {episode_id} not found for match {match_id}")
    if player_id not in _players(con, match_id):
        raise KeyError(f"Unknown player {player_id} for match {match_id}")
    period = int(row["period"])
    pc = next(c for c in period_clocks(con, match_id) if c.period == period)
    start, end = episode_window(
        int(row["anchor_timestamp_ms"]), row["end_timestamp_ms"], pc.start_timestamp_ms, pc.end_timestamp_ms
    )
    samples = [
        s
        for s in pose_window(con, match_id, start, end, period=period)
        if s["player_id"] == player_id and start <= s["timestamp_ms"] <= end
    ]
    return {
        "schema_version": "1.1",
        "match_id": match_id,
        "episode_id": episode_id,
        "player_id": player_id,
        "period": period,
        "start_ms": start,
        "end_ms": end,
        "lineage": "SOURCE",
        "samples": samples,
    }


code_fingerprint()  # pin the fingerprint to the code loaded by this process
