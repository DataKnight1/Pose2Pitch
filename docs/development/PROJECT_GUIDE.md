# Pose2Pitch — project guide

The full guide to the repository: data, store guarantees, analytics modules, results,
quality gates and documentation. The competition summary is the root
[`README.md`](../../README.md) (at most 1,000 words, as the Analytics Cup requires).

**Pose2Pitch** is an open-source football analysis product built on the two
pose-enabled SkillCorner matches, powered by the **Defensive Twin** research engine
(pipeline, store, models and experiments). It combines tracking, 3D body pose and
Dynamic Events. The research question is narrow: **what does 3D body pose add beyond
XY tracking?**

The interface follows *insight first, evidence second, tools third*
([spec 32](../spec/32_INSIGHT_FIRST_EXPERIENCE.md)):

| Destination | What it is for |
|---|---|
| **Match page** (`#/arena`) | A full match in 3D, with expected threat, space control, potential-risk actions and live data on the pitch ([spec 34](../spec/34_MATCH_LAYERS.md)). |
| **Home** (`#/insights`) | The top of the same page. Below the pitch: the research question and its status, the validated tracking-only results, and curated moments, each with observed facts, model estimates, baselines, uncertainty and a deep link. |
| **Match Studio** (`#/studio/<match>/<episode>`) | One defensive episode on a large 2D pitch with synchronized playback: **Observe → Understand → Compare → Explain → Evidence**. Tracking-only reach vs the pose-conditioned estimate, measured torso/head facing, the turn the model charges, the carrier's passing options, what happened next, and every value's lineage. |
| **Research Lab** (`#/lab/...`) | Full-match replay, Tracking and Events pages, physical demand, and model and experiment provenance. Studio links open at the same match, time and player. |

> Status (2026-10-10): both full body-pose archives are verified, ingested and audited.
> The pre-registered pose experiments have run on two matches, each held out in turn.
> - **Movement:** pose adds a small, consistent gain (about 1 %); the primary
>   direction-change test is negative.
> - **Pass target:** the carrier's head direction is a strong predictor, but mainly
>   as a late cue in the last ~0.5 s before release.
>
> All pose metrics remain EXPERIMENTAL. See [implementation status](../IMPLEMENTATION_STATUS.md)
> and the [documentation index](../README.md).

## Supported matches

| Match ID | Fixture |
|---:|---|
| `1925299` | Brisbane Roar vs Perth Glory |
| `1996435` | Sydney FC vs Adelaide United |

## Data: official sources only, verified

`scripts/download_data.py` fetches from `SkillCorner/opendata` at the **pinned commit**
in `config/settings.json`, and the body-pose archives from the Hugging Face dataset
`SkillCorner/opendata-bodypose`. Each file is checked against an independent reference:

- tracking is checked against the Git-LFS SHA-256 at that commit;
- pose archives are checked against the upstream `data/bodypose/MANIFEST.json`;
- small files are checked against git blob ids (`--upstream-clone`).

Verified files are reused. A file that fails verification is quarantined, never
silently replaced. Hashes are recorded in `data/raw/<match>/download_manifest.json`
and in the store (`source_files`). No video or external data is used. Raw data never
enters Git (`tools/repo_hygiene.py` enforces this).

## Quick start (Windows one-click or any OS)

Windows: double-click `RUN_DEFENSIVE_TWIN.bat`. The first run sets everything up, which
takes about a minute when the data is already present. Later runs start the app at once
while nothing has changed (`scripts/launch_ready.py`); `RUN_DEFENSIVE_TWIN.bat setup`
forces the setup. Any OS:

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_data.py --pose-sample     # verified acquisition (+ official pose sample)
python scripts/process_data.py                    # needs the full pose archives
#   ... or, without them:  python scripts/process_data.py --pose-source sample   (partial, labelled)
python scripts/materialize_features.py            # versioned derived tables + lineage catalog (idempotent)
python scripts/validate_data.py                   # strict; add --allow-partial-pose for a labelled partial store
python scripts/build_reports.py                   # post-match reports (artifacts/reports/<id>/)
python -m app.server --open
```

### Optional local photos and badges

Put photos in `Players/<club>/` and badges in `Club Logos/`, then run
`python scripts/prepare_assets.py`. They are UI-only, stay out of Git and are never used in
an analysis. Without them the app shows neutral fallbacks ([spec 22](../spec/22_UI_DATA_LINEAGE.md)).

## What the store guarantees (data contract v2)

- **Period-aware time.** The SkillCorner match clock repeats 45:00 onward in both
  halves (3,231 / 1,011 overlapping timestamps). All keys are `(period, timestamp_ms)`.
  The UI uses a derived, monotonic playback clock ([ADR-0004](../spec/adr/0004-period-aware-playback-clock.md)).
- **Period-aware attacking direction** from `home_team_side`. Dynamic Events
  coordinates are un-mirrored for `right_to_left` rows.
- **Full-resolution pose.** Every source frame and player entry is retained,
  including null joints and per-joint `p90_mae_cm`, with an archive audit.
- **Missing stays missing.** There are no fabricated timestamps, no long pose
  interpolation, and EPV/pressure stay null outside `player_possession`.

- **Versioned derived tables.** Event windows, causal kinematics and pose features
  are materialized with a lineage catalog: source hashes, parameters, code commit.
  Unchanged inputs are skipped; changed inputs fail clearly unless `--replace` is given
  ([ADR-0007](../spec/adr/0007-versioned-derived-tables.md)).

Details: [data contracts](../spec/06_DATA_CONTRACTS.md), [source audit](../data/SKILLCORNER_DATA_AUDIT.md).

## Analytics (all EXPERIMENTAL)

| Layer | Module | Notes |
|---|---|---|
| Body facing | `app/orientation.py` (facing_v2) | labelled chirality + label-free head check; null unless ≥ 2 consistent signals; ball/velocity never used ([ADR-0005](../spec/adr/0005-chirality-consensus-facing.md)) |
| Skeleton quality / features | `app/pose_quality.py`, `app/pose_features.py` | per-feature uncertainty gates |
| Reachability | `app/reachability.py` | Fujimura–Sugihara XY model; pose-conditioned `additive_turn` / `directional_capacity` |
| Interception & space | `app/interception.py` | arrival-time contest, pass-line interception, accessible space |
| Visual access | `app/visual_access.py` | probabilistic field of view from head geometry, uncertainty band, occlusion; **not gaze** |
| Opportunities | `app/opportunities.py` | outcome-independent passing options, exposure / awareness gap |
| Metrics | `app/tactical_metrics.py` | arrival advantage, recovery debt, preparation lead time, valued space, space denial ([spec 31](../spec/31_REACHABILITY_AND_AWARENESS_METRICS.md)) |
| DRS v0.3 | `app/metrics.py` | confidence kept out of the score; missing components → null + named partial |

The dashboard's **Analysis** tab shows reachability, accessible space, the vision
field and passing options for the paused moment. Each view shows its model version,
limitations and an explicit "unavailable" state.

## Results so far (two matches, held-out match)

| Experiment | Result |
|---|---|
| [XY movement baseline v02](../../experiments/exp_20261010_reachability_xy_baseline_v02/README.md) | damped constant-velocity median error 0.22 / 0.63–0.65 / 1.21–1.25 / 1.92–2.00 m at 0.5 / 1 / 1.5 / 2 s; calibrated reachable disk covers 95.7 % / 94.1 % at 1 s but is miscalibrated across horizons and under-covers players faster than 5 m/s |
| [XY pass-choice baseline](../../experiments/exp_20261010_pass_choice_xy_v01/README.md) | pre-registered C1/C2 met: conditional logit on decision-time opportunity features picks the targeted teammate with top-1 0.329 / 0.318 vs nearest-teammate 0.256 / 0.260 (paired CI excludes 0 on both held-out matches; 1,786 decisions) |
| [Pose coverage](../../experiments/exp_20261010_pose_coverage_v01/README.md) | 98.3 % of detected player-frames have pose (strata 96–99.5 %); facing_v2 resolves 97.5 %; pose exists only for camera-detected players (58–66 % of tracked frames) |
| [Pose movement ablation](../../experiments/exp_20261010_pose_reachability_ablation_v01/README.md) | pre-registered S1 (direction change) **not met**; S2 met but small (≈1 % lower displacement error at 1–2 s); S3 not met (a 5–6 % tighter reachable region at 1.5–2 s is a post-hoc observation only) |
| [Pass choice: pose arm](../../experiments/exp_20261010_pass_choice_xy_v01/README.md) | pre-registered criterion **met**: head-to-option angle raises top-1 from 0.33 to 0.55 / 0.32 to 0.49 (Δ log-lik +0.43 [0.33, 0.51] / +0.44 [0.39, 0.49]); *exploratory*: the gain falls ~90 % when the decision is moved to 1.5 s before release, so it is mainly a late cue, not evidence of awareness |

All experiments: [registry](../../experiments/registry.md).

## Tests and quality gates

```bash
pip install -r requirements-dev.txt     # Playwright (browser tests) and ruff
pytest -q                               # unit, contract, integration, scientific and browser tests
ruff format --check . && ruff check .   # Python formatting, lint, docstrings, type annotations
python tools/repo_hygiene.py && python tools/release_check.py
python tools/task_register.py check && python tools/check_docs.py   # task evidence; links, paths, docs structure
python tools/js_style.py                # JavaScript descriptions and 120-column code lines
python scripts/audit_sources.py         # reproducible source audit
```

Pull-request CI runs the same checks without downloading competition data
(`.github/workflows/ci.yml`). Pull requests follow the policy in
`docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md` and its template. A manual workflow verifies the full data (`full-data.yml`).
The UI browser tests (`tests/test_ux_browser.py`) run the real endpoints on the
official-format synthetic fixture and serve them to the static frontend.

With the processed store and a running server, the live checks are:

```bash
python scripts/verify_ux.py --url http://127.0.0.1:8000        # insight-first task path, layouts, motion, fps
python scripts/verify_ui.py --url http://127.0.0.1:8000        # Research Lab workspace (3D, pose, playback)
python scripts/verify_arena.py --url http://127.0.0.1:8000     # match page on both matches (--gpu adds frame times)
python scripts/verify_workspace.py --url http://127.0.0.1:8000 # Lab layouts and physical demand
```

## Optional local presentation assets

Player photos and club logos are UI-only and gitignored. They never enter analytics,
experiments or tests (`config/visual_assets.json`, `scripts/prepare_assets.py`).

## Documentation

Start at the **[documentation index](../README.md)**. It lists every document by
section: product, data, architecture, research, development and release.

| For | Read |
|---|---|
| Coding agents and contributors | [`AGENTS.md`](../../AGENTS.md) (rules) → [agent workflow](../development/AGENT_WORKFLOW.md) (procedure) |
| Live backlog and evidence | [`delivery/tasks.json`](../../delivery/tasks.json) (`python tools/task_register.py board`) and the [execution record](../../delivery/EXECUTION_RECORD.md) |
| Architecture as built | [spec 05](../spec/05_ARCHITECTURE.md), [API contract](../spec/23_API_CONTRACT.md), [ADRs](../spec/adr/README.md) |
| Experiments | [registry](../../experiments/registry.md) and the [record contract](../spec/11_EXPERIMENT_STORE.md) |

## Limitations

Two matches from one league. Pose and tracking are produced separately (median XY
offset 0.36 m). Facing agreement is internal consistency within one estimator.
Visual access is geometry, not perception. Results are descriptive or predictive,
never causal.
