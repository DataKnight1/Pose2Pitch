"""Curated insight cards for the Insights destination (insights_v1, rule insight_rule_v2; ux_v2).

Definitions: docs/user-guide.md. Cards are generated
deterministically from committed experiment records, the processed store and the
pre-declared case-study rule. Nothing is ranked by outcome beyond the documented
filters, and every card carries its status, versions, lineage and limitations.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Callable

import duckdb

from pose2pitch.match import episodes
from pose2pitch.config import ROOT, SETTINGS
from pose2pitch.research.experiment import load_evidence_run
from pose2pitch.match.reports import CASE_RULE_VERSION, CaseRule, pose_experiment_status, representative_sample

INSIGHTS_VERSION = "insights_v1"
INSIGHT_RULE = "insight_rule_v2"
SHOT_EPISODES_PER_MATCH = 3
INSPECTION_EPISODES_PER_MATCH = 3
DISTINCT_ATTACK_GAP_MS = 60000
XY_EXPERIMENT = "exp_20261010_reachability_xy_baseline_v02"
PASS_EXPERIMENT = "exp_20261010_pass_choice_xy_v01"


def _load(root: Path, experiment_id: str) -> tuple[dict, dict] | None:
    """Citable evidence run of an experiment (`pose2pitch.research.experiment.load_evidence_run`), or `None`."""
    return load_evidence_run(root / "outputs" / "experiments" / experiment_id)


def pose_episodes(
    items: list[dict], rule: CaseRule = CaseRule(), inspection_limit: int = INSPECTION_EPISODES_PER_MATCH
) -> list[dict]:
    """Pose episodes of one match to feature on Insights (insight_rule_v2, docs/user-guide.md).

    If any engagement meets case_rule_v1, return the representative case studies: the same seeded draw as the
    post-match report. Otherwise return the earliest `inspection_limit` inspection-only episodes. `items` are
    in episode-list order, and nothing is ranked by outcome.
    """
    eligible = [e for e in items if e["pose"]["status"] == "case_eligible"]
    if eligible:
        chosen = representative_sample(eligible, rule)
    else:
        chosen = [e for e in items if e["pose"]["status"] == "inspectable"][:inspection_limit]
    return sorted(chosen, key=lambda e: (e["anchor_clock_ms"], e["episode_id"]))


def distinct_attacks(items: list[dict], min_gap_ms: int = DISTINCT_ATTACK_GAP_MS) -> list[dict]:
    """Earliest episode of each attack.

    An episode is kept only if it is at least `min_gap_ms` after the last kept one in the
    same period (items are in playback-clock order).
    """
    kept: list[dict] = []
    for item in sorted(items, key=lambda e: (e["anchor_clock_ms"], e["episode_id"])):
        last = kept[-1] if kept else None
        if (
            last is None
            or last["period"] != item["period"]
            or item["anchor_clock_ms"] - last["anchor_clock_ms"] >= min_gap_ms
        ):
            kept.append(item)
    return kept


def _pct(value: float) -> str:
    """Format a share as a percentage with one decimal."""
    return f"{100 * value:.1f}%"


def _ablation_evidence(root: Path) -> dict[str, Any] | None:
    """Per-held-out-match primary (S1) and displacement (S2, 1 s) differences from the committed evidence run."""
    found = load_evidence_run(root / "outputs" / "experiments" / pose_experiment_status(root)["experiment_id"])
    if found is None:
        return None
    run, metrics = found
    a = {f["held_out"]: f["arms"]["torso"]["log_loss_minus_xy"] for f in metrics["A_direction_change"]["folds"]}
    b = {f["held_out"]: f["by_horizon"]["1000"] for f in metrics["B_displacement"]["folds"]}
    return {
        "git_commit": run.get("git_commit"),
        "folds": [
            {
                "match_id": m,
                "torso": a[m],
                "disp": b[m]["pose_minus_xy_residual_mean"],
                "disp_share": -b[m]["pose_minus_xy_residual_mean"][0] / b[m]["xy_residual_mean_error_m"],
            }
            for m in sorted(set(a) & set(b))
        ],
    }


def research_question_card(pose_status: dict[str, str], inspectable: list[dict], root: Path = ROOT) -> dict[str, Any]:
    """The research-question card: status of the pose ablation and its recorded held-out results.

    Shows `pre_registered_blocked` until a clean evidence run exists, then `evidence_recorded`
    with the S1-S3 verdict and per-match confidence intervals.
    """
    full = [m for m, s in pose_status.items() if s == "full"]
    observed = (
        "Full pose archives are processed for " + ", ".join(full) + "."
        if full
        else "Only the official one-phase pose sample (about 12 s of match 1925299, 2nd half 77:34–77:46) is "
        "processed; the full pose archives are not available in this environment."
    )
    experiment = pose_experiment_status(root)
    evidence = _ablation_evidence(root) if experiment["status"] == "evidence_recorded" else None
    if evidence:
        estimate = (
            f"Pre-registered ablation on held-out matches: {experiment['summary']}. Adding pose terms lowers "
            "the 1 s displacement error by "
            + " and ".join(
                f"{1000 * -f['disp'][0]:.1f} mm ({_pct(f['disp_share'])}, {f['match_id']})" for f in evidence["folds"]
            )
            + "."
        )
        uncertainty = (
            " · ".join(
                f"{f['match_id']}: direction-change log-loss {f['torso'][0]:+.4f} (95% CI {f['torso'][1]:+.4f} to "
                f"{f['torso'][2]:+.4f}); "
                f"displacement {1000 * f['disp'][0]:+.1f} mm (95% CI {1000 * f['disp'][1]:+.1f} to "
                f"{1000 * f['disp'][2]:+.1f})"
                for f in evidence["folds"]
            )
            + " (block bootstrap over player × period)."
        )
        limitations = [
            "The displacement gain is about 1% of the error; the primary criterion (S1) is not met.",
            "Turn parameters of reach_pose_v1 are uncalibrated.",
            "Two matches from one league; results are internal to them.",
        ]
    else:
        estimate = (
            "None yet. The pre-registered ablation compares tracking-only and pose-conditioned reachability on "
            "held-out matches; it runs only on the full archives."
        )
        uncertainty = "Not estimated: the experiment has not run."
        limitations = [
            "Turn parameters of reach_pose_v1 are uncalibrated.",
            "Two matches from one league; results would be internal to them.",
        ]
    return {
        "id": "pose-vs-xy",
        "kind": "research_question",
        "status": "evidence_recorded" if evidence else "pre_registered_blocked",
        "headline": "Does 3D body pose tell us anything about defending that XY tracking alone does not?",
        "observed": observed,
        "estimate": estimate,
        "baseline": "Tracking-only reachability (reach_xy_v1), internally validated on both matches.",
        "why_it_matters": "If body orientation changes how quickly a defender can reach a cover position, pose would "
        "add information that positions and velocities cannot. That is the project's central question.",
        "model_versions": {"reach_xy": "reach_xy_v1", "reach_pose": "reach_pose_v1", "facing": "facing_v2"},
        "lineage": "EXPERIMENTAL",
        "uncertainty": uncertainty,
        "limitations": limitations,
        "experiment_id": experiment["experiment_id"],
        "git_commit": evidence["git_commit"] if evidence else None,
        "links": (
            [
                {
                    "label": f"Inspect the model on {e['defender']['short_name']} at {e['clock']}",
                    "href": f"#/studio/{e['match_id']}/{e['episode_id']}/compare",
                }
                for e in inspectable[:2]
            ]
            + [{"label": "Pre-registration and experiment records", "href": "#/lab/models"}]
        ),
    }


def reach_card(root: Path) -> dict[str, Any] | None:
    """Result card of the tracking-only reachability baseline (held-out 1 s coverage per match), or `None`."""
    loaded = _load(root, XY_EXPERIMENT)
    if not loaded:
        return None
    run, metrics = loaded
    folds = sorted(metrics["folds"], key=lambda f: f["held_out_match"])
    per = []
    for f in folds:
        h = f["by_horizon"]["1000"]
        per.append(
            {
                "match_id": f["held_out_match"],
                "coverage": h["R_coverage"]["value"],
                "ci": h["R_coverage"]["ci95"],
                "m2": h["M2"]["median"],
                "m0": h["M0"]["median"],
                "n": h["M2"]["n"],
                "fast_coverage": h["by_speed_band"]["5-99"]["R_coverage"],
            }
        )
    cov = " and ".join(f"{_pct(p['coverage'])} ({p['match_id']})" for p in per)
    return {
        "id": "reach-xy",
        "kind": "research_result",
        "status": "validated_internal",
        "headline": "How far can a player get in one second? A tracking-only model answers with calibrated coverage.",
        "observed": f"{sum(p['n'] for p in per):,} player positions 1 s after each anchor, on held-out matches.",
        "estimate": f"The 1 s reachable disk contains the observed position {cov} of the time.",
        "baseline": " · ".join(
            f"{p['match_id']}: median 1 s error {p['m2']:.2f} m (damped velocity) vs {p['m0']:.2f} m "
            f"(static position)"
            for p in per
        ),
        "why_it_matters": "This is the tracking-only baseline that any pose-conditioned model must beat. Match Studio "
        "draws it as the cyan region around the focal defender.",
        "model_versions": {"reach_xy": "reach_xy_v1"},
        "lineage": "EXPERIMENTAL",
        "uncertainty": " · ".join(f"{p['match_id']}: 95% CI {_pct(p['ci'][0])}–{_pct(p['ci'][1])}" for p in per)
        + " (block bootstrap over player × period).",
        "limitations": [
            "Coverage is lower for fast players (>5 m/s: " + ", ".join(_pct(p["fast_coverage"]) for p in per) + ").",
            "Detected players only; parameters are coverage calibrations, not physiology.",
        ],
        "experiment_id": run.get("experiment_id"),
        "git_commit": run.get("git_commit"),
        "chart": {
            "kind": "coverage",
            "target": 0.95,
            "series": [
                {"label": str(p["match_id"]), "value": round(p["coverage"], 4), "ci": [round(v, 4) for v in p["ci"]]}
                for p in per
            ],
        },
        "links": [{"label": "Experiment record", "href": "#/lab/models"}],
    }


def _pose_arm_note(root: Path) -> str:
    """One sentence on the recorded outcome of the pass-choice pose arm."""
    found = load_evidence_run(root / "outputs" / "experiments" / PASS_EXPERIMENT / "pose_arm")
    if found is None:
        return "The pose arm (does visual access add to it?) is pre-registered and blocked."
    if found[1].get("criterion_met"):
        return (
            "Its pre-registered pose arm met its criterion: where the carrier's head was measured, head-based visual "
            "access adds to the XY model, mainly close to the release (see the post-match reports)."
        )
    return "Its pre-registered pose arm did not meet its criterion (see the post-match reports)."


def pass_card(root: Path) -> dict[str, Any] | None:
    """Result card of the XY pass-choice model versus the nearest-teammate baseline, or `None`."""
    loaded = _load(root, PASS_EXPERIMENT)
    if not loaded:
        return None
    run, metrics = loaded
    folds = sorted(metrics["folds"], key=lambda f: f["held_out_match"])
    per = [
        {
            "match_id": f["held_out_match"],
            "cl": f["models"]["CL"]["top1"][0],
            "b1": f["models"]["B1_nearest"]["top1"][0],
            "diff": f["CL_minus_B1_top1"],
            "n": f["n_test_decisions"],
        }
        for f in folds
    ]
    return {
        "id": "pass-choice-xy",
        "kind": "research_result",
        "status": "validated_internal",
        "headline": (
            "Can positions alone tell which teammate the pass goes to? Better than 'nearest teammate', " "modestly."
        ),
        "observed": f"{sum(p['n'] for p in per):,} completed-pass decisions on held-out matches "
        "(passer and target tracked "
        f"0.3 s before release).",
        "estimate": "Top-1 accuracy of the XY option model: "
        + ", ".join(f"{p['cl']:.3f} ({p['match_id']})" for p in per)
        + ".",
        "baseline": "Nearest teammate: " + ", ".join(f"{p['b1']:.3f}" for p in per) + "; uniform choice: 0.100.",
        "why_it_matters": "Passing options in Match Studio come from this opportunity model. " + _pose_arm_note(root),
        "model_versions": {"opportunities": "opportunities_v1"},
        "lineage": "EXPERIMENTAL",
        "uncertainty": " · ".join(
            f"{p['match_id']}: +{p['diff'][0]:.3f} (95% CI {p['diff'][1]:+.3f} to {p['diff'][2]:+.3f})" for p in per
        )
        + " paired difference vs nearest teammate.",
        "limitations": ["Associational choice model; not the player's intention or decision quality."],
        "experiment_id": run.get("experiment_id"),
        "git_commit": run.get("git_commit"),
        "chart": {
            "kind": "accuracy",
            "series": [
                {"label": str(p["match_id"]), "model": round(p["cl"], 3), "baseline": round(p["b1"], 3)} for p in per
            ],
        },
        "links": [{"label": "Experiment record", "href": "#/lab/models"}],
    }


def _preview(bundle: dict) -> dict[str, Any] | None:
    """Anchor-frame positions for a static pitch thumbnail (SOURCE tracking)."""
    frame = min(bundle.get("frames") or [], key=lambda f: abs(f["t"] - bundle["anchor_timestamp_ms"]), default=None)
    if frame is None:
        return None
    colours = {t["team_id"]: t.get("jersey_color") for t in bundle["actors"]["teams"]}
    index = bundle.get("players", {})
    return {
        "pitch": bundle["pitch"],
        "ball": frame.get("ball"),
        "players": [
            [p[1], p[2], colours.get((index.get(str(p[0])) or {}).get("team_id")), p[3], p[0]] for p in frame["players"]
        ],
        "defender_id": (bundle["actors"]["defender"] or {}).get("player_id"),
        "carrier_id": (bundle["actors"]["carrier"] or {}).get("player_id"),
    }


def episode_card(con: duckdb.DuckDBPyConnection, match_id: int, item: dict, kind: str) -> dict[str, Any]:
    """Insight card for one episode: observed facts, model estimate, uncertainty and Match Studio link."""
    b = episodes.build_episode(con, match_id, item["episode_id"], light=True)
    a = b["summary"]["anchor"] or {}
    d, c = item["defender"], item["carrier"]
    peak = b["summary"].get("drd_peak")
    status = item["pose"]["status"]
    if status == "unavailable":
        estimate = (
            f"Tracking-only, {d['short_name']} needs {a['t_xy_s']:.2f} s to reach the goal-side cover point."
            if a.get("t_xy_s") is not None
            else "Tracking-only estimate unavailable at the engagement frame."
        )
    else:
        estimate = (
            f"Tracking-only {a['t_xy_s']:.2f} s to the cover point at the engagement; the largest orientation "
            f"effect in the episode is +{peak['drd_s']:.2f} s at {episodes.clock_label(peak['t'])}."
            if peak and a.get("t_xy_s") is not None
            else "See the comparison in Match Studio."
        )
    outcome = b["next_action"].get("text") or "Outcome not recorded in the window."
    return {
        "id": f"episode-{match_id}-{item['episode_id']}",
        "kind": kind,
        "status": {"case_eligible": "experimental", "inspectable": "inspection_only", "unavailable": "descriptive"}[
            status
        ],
        "headline": f"{d['short_name']} ({d['team_short']}) "
        f"{episodes.SUBTYPE_LABELS.get(item['subtype'] or 'other', 'engages')} "
        f"{c['short_name']} at {item['clock']} ({item['period_label']})",
        "observed": (
            f"{a['distance_to_carrier_m']:.1f} m apart at the engagement. " if a.get("distance_to_carrier_m") else ""
        )
        + outcome,
        "estimate": estimate,
        "baseline": "Tracking-only reachability (reach_xy_v1)." if status != "unavailable" else None,
        "why_it_matters": (
            "One of the only moments with measured pose: it shows where body orientation enters the "
            "model's time-to-cover estimate."
            if status != "unavailable"
            else "An engagement in a possession that led to a shot; tracking shows the geometry even without pose."
        ),
        "model_versions": {
            "episode": episodes.EPISODE_VERSION,
            "reach_xy": "reach_xy_v1",
            "reach_pose": "reach_pose_v1",
        },
        "lineage": "EXPERIMENTAL",
        "uncertainty": (
            f"Worst core-joint p90 error {item['pose']['worst_core_error_cm']:.2f} cm; facing confidence "
            f"{item['pose']['orientation_confidence']:.0f}%."
            if item["pose"].get("worst_core_error_cm")
            else "No pose: tracking-only."
        ),
        "limitations": (
            [f"Does not meet case_rule_v1 ({item['pose']['reason'].replace('_', ' ')}); inspection only."]
            if status == "inspectable"
            else []
        )
        + ["Pose turn parameters uncalibrated."],
        "match_id": match_id,
        "episode_id": item["episode_id"],
        "pose_status": status,
        "preview": _preview(b),
        "links": [{"label": "Open in Match Studio", "href": f"#/studio/{match_id}/{item['episode_id']}"}],
    }


def coverage_card(listings: dict[int, dict], pose_status: dict[str, str]) -> dict[str, Any]:
    """Data-coverage card: engagements, pose source and case-rule funnel per match."""
    parts, funnel_rows = [], []
    for match_id, listing in sorted(listings.items()):
        if listing.get("status") != "available":
            parts.append(f"{match_id}: episodes unavailable ({listing.get('reason')})")
            continue
        f = listing["funnel"]
        n = sum(f.values())
        parts.append(
            f"{match_id}: {n} engagements, pose {pose_status.get(str(match_id), 'unknown')}, "
            f"{f.get('eligible', 0)} meet the case-study rule"
        )
        funnel_rows.append({"match_id": match_id, "funnel": f, "n": n})
    return {
        "id": "coverage",
        "kind": "data_quality",
        "status": "descriptive",
        "headline": "How much of the data can answer the pose question today?",
        "observed": "; ".join(parts) + ".",
        "estimate": None,
        "baseline": None,
        "why_it_matters": "Case studies follow a rule declared before looking at the data (case_rule_v1). If nothing "
        "is "
        "eligible, nothing is shown as a case study; the rule is not relaxed.",
        "model_versions": {"case_rule": CASE_RULE_VERSION},
        "lineage": "DERIVED",
        "uncertainty": "Counts, no sampling uncertainty.",
        "limitations": ["Pose exists only for detected players and only where the archive is available."],
        "chart": {"kind": "funnel", "rows": funnel_rows},
        "links": [{"label": "Case-study funnel and lineage", "href": "#/lab/models"}],
    }


def build_insights(
    connect: Callable[[], AbstractContextManager[duckdb.DuckDBPyConnection]],
    settings: dict = SETTINGS,
    root: Path = ROOT,
) -> dict[str, Any]:
    """All cards in insight_rule_v2 order. `connect` is pose2pitch.data.db.connect (store may be missing)."""
    cards: list[dict[str, Any]] = []
    listings: dict[int, dict] = {}
    pose_status: dict[str, str] = {}
    episode_cards: list[dict] = []
    inspectable: list[dict] = []
    store = True
    try:
        with connect() as con:
            from pose2pitch.data.services import _pose_source

            for match_id in settings["matches"]:
                pose_status[str(match_id)] = _pose_source(con, match_id)["status"]
                listing = episodes.list_episodes(con, match_id)
                listings[match_id] = listing
                if listing["status"] != "available":
                    continue
                items = listing["episodes"]
                for item in items:
                    item["match_id"] = match_id
                posed = pose_episodes(items)
                inspectable += posed
                episode_cards += [episode_card(con, match_id, e, "pose_episode") for e in posed]
                shots = distinct_attacks(
                    [e for e in items if e["pose"]["status"] == "unavailable" and e["outcome"]["lead_to_shot"]]
                )
                episode_cards += [episode_card(con, match_id, e, "xy_episode") for e in shots[:SHOT_EPISODES_PER_MATCH]]
    except FileNotFoundError:
        store = False
    cards.append(research_question_card(pose_status, inspectable, root))
    cards += [c for c in (reach_card(root), pass_card(root)) if c]
    cards += episode_cards
    if store:
        cards.append(coverage_card(listings, pose_status))
    return {
        "schema_version": "1.1",
        "insights_version": INSIGHTS_VERSION,
        "rule": INSIGHT_RULE,
        "store_available": store,
        "pose_status": pose_status,
        "cards": cards,
        "claim_policy": "docs/research.md",
        "note": (
            "Cards are generated from committed experiment records and the processed store; statuses are not "
            "editorial."
        ),
    }
