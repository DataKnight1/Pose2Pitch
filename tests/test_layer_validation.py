"""Helpers of the layer validation experiment on synthetic values (scripts/experiments/run_layer_validation.py)."""

import importlib
import math
import sys
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "experiments"))
validation = importlib.import_module("run_layer_validation")


def test_ranks_average_ties() -> None:
    ranks: NDArray[np.float64] = validation._ranks(np.asarray([10.0, 20.0, 20.0, 5.0]))
    assert ranks.tolist() == [2.0, 3.5, 3.5, 1.0]


def test_spearman_uses_only_cells_valued_in_both_surfaces() -> None:
    rho, cells = validation.spearman([1.0, 2.0, None, 3.0, 4.0], [10.0, 20.0, 5.0, 30.0, None])
    assert cells == 3
    assert math.isclose(rho, 1.0)
    reversed_rho, _ = validation.spearman([1.0, 2.0, 3.0], [3.0, 2.0, 1.0])
    assert math.isclose(reversed_rho, -1.0)


def test_nearest_cell_is_the_cell_that_contains_the_point() -> None:
    centres: NDArray[np.float64] = validation.cell_centres()
    index: int = validation.nearest_cell(centres, float(centres[37, 0]) + 1.0, float(centres[37, 1]) - 1.0)
    assert index == 37


def test_auc_summary_separates_perfectly_and_reports_counts() -> None:
    labels: list[bool] = [True] * 30 + [False] * 30
    scores: list[float] = [1.0 + i for i in range(30)] + [-1.0 - i for i in range(30)]
    blocks: list[str] = [str(i % 10) for i in range(60)]
    summary = validation.auc_summary(labels, scores, blocks)
    assert summary["auc"] == 1.0 and summary["n"] == 60 and summary["positives"] == 30
    assert summary["low"] == 1.0


def test_auc_summary_without_both_outcomes_is_empty() -> None:
    summary = validation.auc_summary([True, True], [0.2, 0.4], ["a", "b"])
    assert summary["auc"] is None and summary["n"] == 2
