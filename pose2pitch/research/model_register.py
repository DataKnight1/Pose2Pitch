"""What each model on the match page is, how far it has been checked, and with which numbers (model_register_v1).

The numbers come from the experiment records, so the page never states more than the
record holds. Evidence levels follow AGENTS.md section 9.4.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, TypedDict

from pose2pitch.config import ROOT, SETTINGS

MODEL_REGISTER_VERSION: str = "model_register_v1"
NOT_CHECKED: str = "Not checked yet."
LAYER_VALIDATION: str = "outputs/experiments/exp_20261213_layer_validation_v02"
REACH_BASELINE: str = "outputs/experiments/exp_20261010_reachability_xy_baseline_v02"
Evidence = Literal["empirically supported", "partly supported", "descriptive", "provider value", "not validated"]


class ModelCard(TypedDict):
    """One model as the match page explains it."""

    id: str
    name: str
    version: str
    shown_as: str
    evidence: Evidence
    checked: str
    limits: list[str]
    record: str


class ReachDisplay(TypedDict):
    """Parameters the browser needs to draw the one-second reach of a player."""

    horizon_s: float
    reaction_s: float
    max_speed_mps: float
    max_accel_mps2: float


def _metrics(folder: str, root: Path) -> dict[str, object]:
    """`metrics.json` of an experiment, or an empty document when it has not run."""
    try:
        loaded: object = json.loads((root / folder / "metrics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _auc(summary: object) -> str:
    """`0.64 [0.58, 0.70]` from a stored AUC summary, or `not run`."""
    if not isinstance(summary, dict) or not isinstance(summary.get("auc"), float):
        return "not run"
    return f"{summary['auc']:.2f} [{summary['low']:.2f}, {summary['high']:.2f}]"


def model_cards(root: Path = ROOT) -> list[ModelCard]:
    """The models of the match page, each with its evidence level and the numbers behind it."""
    layers: dict[str, object] = _metrics(LAYER_VALIDATION, root)
    control: object = layers.get("control", {})
    by_match: dict[str, object] = control if isinstance(control, dict) else {}
    control_aucs: str = " and ".join(
        _auc(result.get("control_auc")) for result in by_match.values() if isinstance(result, dict)
    )
    provider_aucs: str = " and ".join(
        _auc(result.get("provider_xpass_completion_auc")) for result in by_match.values() if isinstance(result, dict)
    )
    shots: object = layers.get("threat_shots", [])
    shot_rows: list[object] = shots if isinstance(shots, list) else []
    surface_aucs: str = " and ".join(_auc(r.get("surface_auc")) for r in shot_rows if isinstance(r, dict))
    xthreat_aucs: str = " and ".join(_auc(r.get("provider_xthreat_auc")) for r in shot_rows if isinstance(r, dict))
    reliability: object = layers.get("threat_reliability", {})
    rho: object = reliability.get("spearman") if isinstance(reliability, dict) else None
    coverage: list[float] = list(SETTINGS["research"]["reachability_display"]["held_out_coverage_at_1s"])
    return [
        {
            "id": "pass_threat",
            "name": "Pass threat (xT)",
            "version": "pass_threat_v2",
            "shown_as": "Each pass flies as an arc coloured by SkillCorner's threat value of the pass.",
            "evidence": "provider value",
            "checked": f"In these two matches the value separated passes that led to a shot: AUC {xthreat_aucs}."
            if xthreat_aucs
            else NOT_CHECKED,
            "limits": ["SkillCorner's model, not this project's. Its method is not published in the data."],
            "record": LAYER_VALIDATION,
        },
        {
            "id": "threat_surface",
            "name": "Threat squares",
            "version": "threat_surface_v1",
            "shown_as": "Squares replace the grass, coloured by the mean SkillCorner threat offered there.",
            "evidence": "empirically supported" if isinstance(rho, float) and surface_aucs else "descriptive",
            "checked": (
                f"Stable between the two matches (rank correlation {rho:.3f}). Built from one match, it picked out "
                f"the passes that led to a shot in the other: AUC {surface_aucs}."
                if isinstance(rho, float) and surface_aucs
                else NOT_CHECKED
            ),
            "limits": ["Describes where threat was offered in two matches; not a complete expected-threat model."],
            "record": LAYER_VALIDATION,
        },
        {
            "id": "pitch_control",
            "name": "Space control",
            "version": "pitch_control_v1",
            "shown_as": "Squares take the colour of the team that would reach them first.",
            "evidence": "empirically supported" if control_aucs else "descriptive",
            "checked": (
                f"Completed passes went to squares where the passing team had more control: AUC {control_aucs}. "
                f"SkillCorner's completion model, which also knows the pass, reaches {provider_aucs}."
                if control_aucs
                else NOT_CHECKED
            ),
            "limits": ["Fixed parameters; the percentages are not calibrated probabilities."],
            "record": LAYER_VALIDATION,
        },
        {
            "id": "reach",
            "name": "One-second reach",
            "version": "reach_xy_v1",
            "shown_as": "A ring under the selected player: where they can be one second from now.",
            "evidence": "empirically supported",
            "checked": (
                f"Calibrated on one match, it held {coverage[0]:.1%} and {coverage[1]:.1%} of the real positions "
                "one second later in the other match (target 95%)."
            ),
            "limits": ["Miscalibrated at other horizons; the fastest players are under-covered."],
            "record": REACH_BASELINE,
        },
        {
            "id": "body_load",
            "name": "Body load",
            "version": "body_load_v1",
            "shown_as": "A leg or arm turns yellow or red during hard braking, a sharp cut, a sprint or a hand down.",
            "evidence": "not validated",
            "checked": (
                "There are no injury records in the data, so it cannot be tested against injuries. The planted-leg "
                "rule agreed with the foot nearest the ground in about 80% of checked actions (a consistency check)."
            ),
            "limits": [
                "Marks potential-risk actions to review. It does not predict injuries and gives no probability.",
                "Thresholds are project settings motivated by video studies of injuries, not medical limits.",
            ],
            "record": "docs/methods-and-metrics.md",
        },
        {
            "id": "live",
            "name": "Live data",
            "version": "live_match_v1",
            "shown_as": "Score, passes, threat, duels, possession and distance, counted up to the playhead.",
            "evidence": "descriptive",
            "checked": "Counts of SkillCorner events; the totals equal the final scores of both matches (0-1 and 4-1).",
            "limits": ["Only goals that SkillCorner attaches to a shot are counted."],
            "record": "docs/methods-and-metrics.md",
        },
    ]


def reach_display() -> ReachDisplay:
    """The calibrated one-second reach parameters from the settings."""
    reach: dict[str, float] = SETTINGS["research"]["reachability_display"]
    return {
        "horizon_s": 1.0,
        "reaction_s": float(reach["reaction_s"]),
        "max_speed_mps": float(reach["max_speed_mps"]),
        "max_accel_mps2": float(reach["max_accel_mps2"]),
    }


def model_register(root: Path = ROOT) -> dict[str, object]:
    """The register as the API serves it."""
    return {
        "metric_version": MODEL_REGISTER_VERSION,
        "models": model_cards(root),
        "reach": reach_display(),
    }
