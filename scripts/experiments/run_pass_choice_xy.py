"""exp_20261010_pass_choice_xy_v01 — pre-registered; see the experiment README.

python scripts/experiments/run_pass_choice_xy.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import numpy as np  # noqa: E402

from app.config import SETTINGS  # noqa: E402
from app.decisions import DECISIONS_VERSION, OPTION_FEATURES, load_pass_decisions, option_matrix  # noqa: E402
from app.evaluation import block_bootstrap_ci, fit_conditional_logit, group_splits  # noqa: E402
from app.experiment import ExperimentRun  # noqa: E402
from app.opportunities import OPPORTUNITIES_VERSION  # noqa: E402

EXPERIMENT_ID = "exp_20261010_pass_choice_xy_v01"
PARAMS = {
    "decisions_version": DECISIONS_VERSION,
    "opportunities_version": OPPORTUNITIES_VERSION,
    "decision_offset_frames": 3,
    "features": list(OPTION_FEATURES),
    "l2": 1.0,
    "motion": {"reaction_s": 0.2, "max_accel_mps2": 7.0, "max_speed_mps": 8.0},
    "ball": {"speed_mps": 15.0, "contest_margin_s": 0.25},
    "bootstrap": {"n": 1000, "seed": 20261010, "blocks": "match,period,carrier"},
    "split": "leave_one_match_out",
}


def per_decision(prob: np.ndarray, decision: np.ndarray, chosen: np.ndarray) -> dict[str, np.ndarray]:
    """Per-decision top-1 (ties split), top-3 and log-likelihood of the chosen option."""
    ids = np.unique(decision)
    top1, top3, loglik = [], [], []
    for d in ids:
        idx = np.flatnonzero(decision == d)
        p = prob[idx]
        c = int(np.flatnonzero(chosen[idx])[0])
        order = np.argsort(-p, kind="mergesort")
        best = p.max()
        top1.append(float(p[c] == best) / max(1, int(np.sum(p == best))))  # ties split
        top3.append(float(c in order[:3]))
        loglik.append(float(np.log(max(p[c], 1e-12))))
    return {"decision": ids, "top1": np.array(top1), "top3": np.array(top3), "loglik": np.array(loglik)}


def baselines(m: dict, mask: np.ndarray) -> dict[str, np.ndarray]:
    """Baseline choice probabilities: uniform over options (B0) and nearest teammate (B1, ties split)."""
    dec, dist = m["decision"][mask], m["distance"][mask]
    uniform = np.zeros(mask.sum())
    nearest = np.zeros(mask.sum())
    for d in np.unique(dec):
        idx = np.flatnonzero(dec == d)
        uniform[idx] = 1 / len(idx)
        near = idx[dist[idx] == dist[idx].min()]
        nearest[near] = 1 / len(near)
    return {"B0_uniform": uniform, "B1_nearest": nearest}


def main() -> int:
    """Run the pre-registered XY pass-choice experiment and write its record."""
    db = Path(SETTINGS["database_path"])
    with ExperimentRun(EXPERIMENT_ID, PARAMS, seed=20261010) as run:
        decisions, excluded = [], {}
        with duckdb.connect(str(db), read_only=True) as con:
            run.record_inputs(con, SETTINGS["matches"])
            for match in SETTINGS["matches"]:
                r = load_pass_decisions(con, match, PARAMS["decision_offset_frames"])
                decisions += r["decisions"]
                excluded[str(match)] = r["excluded"]
        m = option_matrix(decisions)
        block_of = {k: f"{d['match_id']}:{d['period']}:{d['carrier']}" for k, d in enumerate(decisions)}
        b = PARAMS["bootstrap"]
        metrics = {
            "n_decisions": len(decisions),
            "n_options": int(len(m["x"])),
            "excluded": excluded,
            "chosen_feasible_share": float(
                np.mean([o["feasible"] is True for d in decisions for o in d["options"] if o["chosen"]])
            ),
            "option_feasible_share": float(np.mean([o["feasible"] is True for d in decisions for o in d["options"]])),
            "folds": [],
        }
        for held_out, train, test in group_splits(m["group"]):
            model = fit_conditional_logit(m["x"][train], m["decision"][train], m["chosen"][train], l2=PARAMS["l2"])
            probs = {"CL": model.probabilities(m["x"][test], m["decision"][test]), **baselines(m, test)}
            scored = {name: per_decision(p, m["decision"][test], m["chosen"][test]) for name, p in probs.items()}
            blocks = np.array([block_of[int(d)] for d in scored["CL"]["decision"]], dtype=object)
            fold = {
                "held_out_match": int(held_out),
                "n_test_decisions": int(len(blocks)),
                "coefficients_standardized": dict(zip(OPTION_FEATURES, map(float, model.coef))),
                "models": {},
            }
            for name, s in scored.items():
                fold["models"][name] = {
                    k: block_bootstrap_ci(s[k], blocks, np.mean, b["n"], b["seed"]) for k in ("top1", "top3", "loglik")
                }
            fold["CL_minus_B1_top1"] = block_bootstrap_ci(
                scored["CL"]["top1"] - scored["B1_nearest"]["top1"], blocks, np.mean, b["n"], b["seed"]
            )
            fold["CL_minus_B0_loglik"] = block_bootstrap_ci(
                scored["CL"]["loglik"] - scored["B0_uniform"]["loglik"], blocks, np.mean, b["n"], b["seed"]
            )
            metrics["folds"].append(fold)
        run.metrics = metrics
    for fold in metrics["folds"]:
        print(f"held-out {fold['held_out_match']} n={fold['n_test_decisions']}")
        for name, s in fold["models"].items():
            print(
                f"  {name:10s} top1 {s['top1'][0]:.3f} [{s['top1'][1]:.3f},{s['top1'][2]:.3f}] "
                f"top3 {s['top3'][0]:.3f} loglik {s['loglik'][0]:.3f}"
            )
        print(f"  CL-B1 top1 {fold['CL_minus_B1_top1']}  CL-B0 loglik {fold['CL_minus_B0_loglik']}")
    return 0


if __name__ == "__main__":
    # No options: this makes `--help` print usage instead of starting a run that rewrites the record.
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    raise SystemExit(main())
