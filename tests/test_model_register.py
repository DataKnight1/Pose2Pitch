"""The model register states only what the experiment records hold (pose2pitch/research/model_register.py)."""

import json
from pathlib import Path

from pose2pitch.research.model_register import LAYER_VALIDATION, model_cards, model_register


def _record(root: Path) -> None:
    """A synthetic layer-validation record with round numbers."""
    folder: Path = root / LAYER_VALIDATION
    folder.mkdir(parents=True)
    auc = {"auc": 0.6, "low": 0.55, "high": 0.65}
    folder.joinpath("metrics.json").write_text(
        json.dumps(
            {
                "control": {"1": {"control_auc": auc, "provider_xpass_completion_auc": auc}},
                "threat_reliability": {"spearman": 0.9},
                "threat_shots": [{"surface_auc": auc, "provider_xthreat_auc": auc}],
            }
        )
    )


def test_every_card_has_an_evidence_level_and_a_record() -> None:
    cards = model_cards()
    assert {card["id"] for card in cards} >= {"pass_threat", "threat_surface", "pitch_control", "reach", "body_load"}
    assert all(card["evidence"] and card["record"] and card["checked"] for card in cards)


def test_numbers_come_from_the_record(tmp_path: Path) -> None:
    _record(tmp_path)
    cards = {card["id"]: card for card in model_cards(tmp_path)}
    assert "0.60 [0.55, 0.65]" in cards["pitch_control"]["checked"]
    assert "0.900" in cards["threat_surface"]["checked"]


def test_without_a_record_nothing_is_claimed(tmp_path: Path) -> None:
    cards = {card["id"]: card for card in model_cards(tmp_path)}
    for name in ("pass_threat", "threat_surface", "pitch_control"):
        assert cards[name]["checked"] == "Not checked yet."
        assert cards[name]["evidence"] != "empirically supported"


def test_body_load_never_claims_to_predict_injuries() -> None:
    card = {card["id"]: card for card in model_cards()}["body_load"]
    assert card["evidence"] == "not validated"
    assert "does not predict injuries" in " ".join(card["limits"])


def test_the_register_carries_the_reach_parameters() -> None:
    reach = model_register()["reach"]
    assert reach["horizon_s"] == 1.0 and reach["max_speed_mps"] > 0
