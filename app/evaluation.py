"""Evaluation utilities for grouped, leakage-controlled experiments (P4).

* Splits are by group (match, or match x period), never random frames.
* Confidence intervals use a block bootstrap over caller-supplied blocks
  (e.g. player x period), because samples within a block are correlated.
* Anything fitted (scales, coefficients, standardization) uses training rows only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Hashable, Iterable, Sequence

import numpy as np

EVALUATION_VERSION = "evaluation_v1"


def group_splits(groups: Sequence[Hashable]) -> list[tuple[Hashable, np.ndarray, np.ndarray]]:
    """Leave-one-group-out: `(held_out_group, train_mask, test_mask)` per distinct group."""
    arr = np.asarray(groups, dtype=object)
    return [(g, arr != g, arr == g) for g in sorted(set(arr.tolist()), key=str)]


def block_bootstrap_ci(values: np.ndarray, blocks: Sequence[Hashable], statistic: Callable[[np.ndarray], float] = np.mean,
                       n_boot: int = 1000, seed: int = 20261010, alpha: float = 0.05) -> tuple[float, float, float]:
    """(point, low, high) resampling whole blocks with replacement."""
    values = np.asarray(values, dtype=float)
    keys = np.asarray(blocks, dtype=object)
    unique = list(dict.fromkeys(keys.tolist()))
    index = {k: np.flatnonzero(keys == k) for k in unique}
    point = float(statistic(values))
    if len(unique) < 2:
        return point, math.nan, math.nan
    rng = np.random.default_rng(seed)
    stats = np.empty(n_boot)
    for b in range(n_boot):
        chosen = rng.integers(0, len(unique), len(unique))
        stats[b] = statistic(values[np.concatenate([index[unique[i]] for i in chosen])])
    return point, float(np.quantile(stats, alpha / 2)), float(np.quantile(stats, 1 - alpha / 2))


def paired_block_bootstrap_diff(a: np.ndarray, b: np.ndarray, blocks: Sequence[Hashable], n_boot: int = 1000,
                                seed: int = 20261010) -> tuple[float, float, float]:
    """Mean(a - b) with a block-bootstrap CI (paired rows)."""
    return block_bootstrap_ci(np.asarray(a, float) - np.asarray(b, float), blocks, np.mean, n_boot, seed)


def calibrate_scale(contains: Callable[[float], np.ndarray], target: float = 0.95, lo: float = 0.3,
                    hi: float = 3.0, iterations: int = 40) -> float:
    """Smallest scale whose coverage (mean of `contains(scale)`) reaches `target` (monotone)."""
    if contains(hi).mean() < target:
        return hi
    for _ in range(iterations):
        mid = (lo + hi) / 2
        if contains(mid).mean() >= target:
            hi = mid
        else:
            lo = mid
    return hi


# --------------------------------------------------------------- probabilistic scores

def log_loss(y: np.ndarray, p: np.ndarray, eps: float = 1e-12) -> float:
    p = np.clip(np.asarray(p, float), eps, 1 - eps)
    y = np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def brier(y: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2))


def auc(y: np.ndarray, p: np.ndarray) -> float:
    """Rank-based ROC AUC (ties averaged); nan if one class is absent."""
    y = np.asarray(y, bool)
    p = np.asarray(p, float)
    n_pos, n_neg = y.sum(), (~y).sum()
    if n_pos == 0 or n_neg == 0:
        return math.nan
    order = np.argsort(p, kind="mergesort")
    ranks = np.empty(len(p))
    sorted_p = p[order]
    i = 0
    while i < len(p):
        j = i
        while j + 1 < len(p) and sorted_p[j + 1] == sorted_p[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    y, p = np.asarray(y, float), np.asarray(p, float)
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if mask.any():
            out.append({"bin": [round(lo, 2), round(hi, 2)], "n": int(mask.sum()),
                        "mean_p": float(p[mask].mean()), "observed": float(y[mask].mean())})
    return out


@dataclass
class LogisticModel:
    """L2-regularized logistic regression fitted by Newton/IRLS on standardized features."""
    coef: np.ndarray
    intercept: float
    mean: np.ndarray
    scale: np.ndarray

    def predict(self, x: np.ndarray) -> np.ndarray:
        z = ((np.asarray(x, float) - self.mean) / self.scale) @ self.coef + self.intercept
        return 1.0 / (1.0 + np.exp(-np.clip(z, -35, 35)))


def fit_logistic(x: np.ndarray, y: np.ndarray, l2: float = 1.0, iterations: int = 50) -> LogisticModel:
    x, y = np.asarray(x, float), np.asarray(y, float)
    mean = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale == 0] = 1.0
    z = (x - mean) / scale
    design = np.column_stack([np.ones(len(z)), z])
    w = np.zeros(design.shape[1])
    penalty = np.eye(design.shape[1]) * l2
    penalty[0, 0] = 0.0
    for _ in range(iterations):
        p = 1.0 / (1.0 + np.exp(-np.clip(design @ w, -35, 35)))
        grad = design.T @ (p - y) + penalty @ w
        hess = (design * (p * (1 - p))[:, None]).T @ design + penalty
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    return LogisticModel(w[1:], float(w[0]), mean, scale)


def summarize_errors(errors: np.ndarray, blocks: Sequence[Hashable], n_boot: int = 1000, seed: int = 20261010) -> dict:
    mean, lo, hi = block_bootstrap_ci(errors, blocks, np.mean, n_boot, seed)
    median, mlo, mhi = block_bootstrap_ci(errors, blocks, np.median, n_boot, seed)
    return {"n": int(len(errors)), "mean": mean, "mean_ci95": [lo, hi], "median": median, "median_ci95": [mlo, mhi]}


def blocks_of(*columns: Iterable) -> list[tuple]:
    return list(zip(*columns))
