"""Evaluation utilities: grouped splits, block bootstrap, calibration and choice models."""

import math

import numpy as np
import pytest

from pose2pitch.research.evaluation import (
    auc,
    block_bootstrap_ci,
    brier,
    calibrate_scale,
    calibration_table,
    fit_logistic,
    group_splits,
    log_loss,
    paired_block_bootstrap_diff,
)


def test_group_splits_hold_out_whole_groups():
    groups = [1, 1, 2, 2, 2, 3]
    splits = group_splits(groups)
    assert [g for g, *_ in splits] == [1, 2, 3]
    for g, train, test in splits:
        assert not (train & test).any() and (train | test).all()
        assert set(np.asarray(groups)[test]) == {g}


def test_block_bootstrap_is_deterministic_and_wider_for_correlated_blocks():
    rng = np.random.default_rng(0)
    block_means = rng.normal(0, 1, 20)
    values = np.repeat(block_means, 50) + rng.normal(0, 0.01, 1000)
    blocks = np.repeat(np.arange(20), 50)
    point, lo, hi = block_bootstrap_ci(values, blocks, n_boot=300)
    assert lo < point < hi
    assert block_bootstrap_ci(values, blocks, n_boot=300) == (point, lo, hi)
    _, ilo, ihi = block_bootstrap_ci(values, np.arange(1000), n_boot=300)  # naive iid blocks
    assert (hi - lo) > 2 * (ihi - ilo)
    assert math.isnan(block_bootstrap_ci(values, np.zeros(1000), n_boot=10)[1])


def test_paired_difference():
    point, lo, hi = paired_block_bootstrap_diff(np.ones(40) * 2, np.ones(40), np.repeat(np.arange(8), 5), n_boot=200)
    assert point == pytest.approx(1.0) and lo == pytest.approx(1.0) and hi == pytest.approx(1.0)


def test_calibrate_scale_reaches_target_coverage():
    distances = np.linspace(0, 1, 1001)
    scale = calibrate_scale(lambda k: distances <= 0.5 * k, target=0.9)
    assert (distances <= 0.5 * scale).mean() >= 0.9
    assert scale == pytest.approx(1.8, abs=0.01)
    assert calibrate_scale(lambda k: np.zeros(3, bool), target=0.9, hi=2.0) == 2.0


def test_probabilistic_scores():
    y = np.array([0, 0, 1, 1])
    assert auc(y, np.array([0.1, 0.4, 0.35, 0.8])) == pytest.approx(0.75)
    assert auc(y, np.array([0.5, 0.5, 0.5, 0.5])) == pytest.approx(0.5)
    assert math.isnan(auc(np.ones(3), np.ones(3)))
    assert brier(y, y) == 0 and log_loss(y, np.full(4, 0.5)) == pytest.approx(math.log(2))
    table = calibration_table(y, np.array([0.05, 0.15, 0.85, 0.95]), bins=2)
    assert [row["n"] for row in table] == [2, 2] and table[1]["observed"] == 1.0


def test_logistic_regression_recovers_signal():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(4000, 2))
    p = 1 / (1 + np.exp(-(1.5 * x[:, 0] - 0.5)))
    y = rng.random(4000) < p
    model = fit_logistic(x, y, l2=0.1)
    assert model.coef[0] > 1.0 and abs(model.coef[1]) < 0.15
    assert auc(y, model.predict(x)) > 0.8


def test_conditional_logit_recovers_choice_preference():
    from pose2pitch.research.evaluation import fit_conditional_logit

    rng = np.random.default_rng(3)
    rows, decision, chosen = [], [], []
    for d in range(1500):
        n = rng.integers(3, 8)
        x = rng.normal(size=(n, 2))
        utility = 2.0 * x[:, 0]  # only feature 0 matters
        p = np.exp(utility - utility.max())
        p /= p.sum()
        c = rng.choice(n, p=p)
        rows.append(x)
        decision += [d] * n
        chosen += [i == c for i in range(n)]
    x = np.vstack(rows)
    model = fit_conditional_logit(x, np.array(decision), np.array(chosen), l2=0.1)
    assert model.coef[0] > 1.5 and abs(model.coef[1]) < 0.15
    probs = model.probabilities(x, np.array(decision))
    sums = np.bincount(np.array(decision), weights=probs)
    assert np.allclose(sums, 1.0)


def test_expected_calibration_error():
    from pose2pitch.research.evaluation import expected_calibration_error
    import numpy as np

    y = np.array([0, 0, 1, 1])
    assert expected_calibration_error(y, np.array([0.0, 0.0, 1.0, 1.0])) == 0.0  # perfect
    assert abs(expected_calibration_error(y, np.array([0.5, 0.5, 0.5, 0.5])) - 0.0) < 1e-12  # 0.5 vs 0.5 observed
    assert abs(expected_calibration_error(np.array([0, 0]), np.array([0.9, 0.9])) - 0.9) < 1e-12
