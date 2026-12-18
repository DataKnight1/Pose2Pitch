# Pose2Pitch documentation

The map of every document in the repository. Agents start with
[`AGENTS.md`](../AGENTS.md) (the rules) and the
[agent workflow](development/AGENT_WORKFLOW.md) (the procedure). The current state of
the project is summarized in [implementation status](IMPLEMENTATION_STATUS.md); the live
backlog is [`delivery/tasks.json`](../delivery/tasks.json) with its
[execution record](../delivery/EXECUTION_RECORD.md).

**How the documents are organized**

- **Specifications** (`spec/NN_*.md`) are normative for their topic. Their paths are
  stable identifiers ("spec 27"): code, tests and two API responses cite them, so they
  stay in `spec/` and are listed below by section.
- **Architecture decision records** (`spec/adr/`) record why something was decided.
  This includes decisions later superseded; an ADR's status says which.
- **Section folders** (`product/`, `data/`, `architecture/`, `research/`,
  `development/`, `release/`) hold the other documents: audits, guides and protocols.
- **Archive** (`archive/`) holds superseded plans and notes, kept for provenance.
  Archived documents are never normative.
- `tools/check_docs.py` (run in CI) fails if a document under `docs/` is missing from
  this index, or if a local link or quoted path is broken.

## Product

What the product is for, what users see, and how values are presented.

| Document | Purpose |
|---|---|
| [00 Project charter](spec/00_PROJECT_CHARTER.md) | mission, scope, success criteria |
| [03 Product requirements](spec/03_PRODUCT_REQUIREMENTS.md) | users, use cases, functional requirements |
| [16 Business approach](spec/16_BUSINESS_APPROACH.md) | practitioner value and positioning |
| [32 Insight-first experience](spec/32_INSIGHT_FIRST_EXPERIENCE.md) | **current** information architecture: the match page, Match Studio, Research Lab; episode and insight rules; design system |
| [04 Dashboard visual spec](spec/04_DASHBOARD_VISUAL_SPEC.md) | visual-truth and null rules (its layout is superseded by spec 32) |
| [22 UI data lineage](spec/22_UI_DATA_LINEAGE.md) | source or formula of every UI value; optional local assets |
| [33 Defensive Twin](spec/33_DEFENSIVE_TWIN.md) | biomechanics, readiness, directional pitch control, visual access and tactical snapshot contracts |
| [34 Match layers](spec/34_MATCH_LAYERS.md) | expected threat, space control, potential-risk actions and live data on the match page |
| [35 Static portal](spec/35_STATIC_PORTAL.md) | private packages and public build |
| [29 Match data pages](spec/29_MATCH_DATA_PAGES.md) | integrated Tracking and Events pages over processed data. [ADR-0008](spec/adr/0008-native-match-data-pages.md) records the migration |
| [30 Team pose playback](spec/30_TEAM_POSE_PLAYBACK.md) | measured team bodies in playback |
| [28 Demo performance and risk model](spec/28_DEMO_PERFORMANCE_RISK_MODEL.md) | physical-demand review layer (descriptive, non-medical) |
| [UX audit](product/UX_AUDIT.md) | findings before the redesign and the before/after flow (2026-10-10) |
| [Human evaluation protocol](product/HUMAN_EVALUATION.md) | task-based study with unfamiliar analysts (P5-04, pending) |

## Data

Sources, contracts and the pipeline from raw files to the processed store.

| Document | Purpose |
|---|---|
| [02 Source registry](spec/02_SOURCE_REGISTRY.md) | allowed sources and their precedence |
| [06 Data contracts](spec/06_DATA_CONTRACTS.md) | store contract v2: keys, clocks, tables, derived tables |
| [07 Data pipeline](spec/07_DATA_PIPELINE.md) | acquire → inventory → ingest → validate → materialize; the real commands |
| [24 Configuration and secrets](spec/24_CONFIG_AND_SECRETS.md) | `config/settings.json`, parameters, no secrets |
| [Data sources](data/DATA_SOURCES.md) | download URLs at the pinned revision |
| [SkillCorner data audit](data/SKILLCORNER_DATA_AUDIT.md) | measured source facts and defects D1–D7 (P0-03; cited by code) |

## Architecture

How the system is built.

| Document | Purpose |
|---|---|
| [05 Architecture](spec/05_ARCHITECTURE.md) | **as built**: FastAPI + DuckDB + flat Python modules + vanilla ES modules; module map |
| [23 API contract](spec/23_API_CONTRACT.md) | every endpoint, payload and error |
| [13 Engineering standards](spec/13_ENGINEERING_STANDARDS.md) | Python, JavaScript, API, error and security rules |
| [26 Performance budget](spec/26_PERFORMANCE_BUDGET.md) | pipeline, API and frontend targets |
| [ADR-0009 Defensive Twin snapshots](spec/adr/0009-on-demand-defensive-twin.md) | on-demand analysis across match moments, targets and horizons |
| [ADR-0010 Immersive match view](spec/adr/0010-immersive-match-view.md) | camera placement, bounded replay, display-only alignment and sample continuity |
| [ADR-0011 One match page](spec/adr/0011-one-match-page-with-layers.md) | scroll flight, model layers on the pitch, body-load signal and live data |
| [ADR-0012 Match analysis](spec/adr/0012-match-analysis.md) | match dashboard and measured running examples |
| [ADR-0013 Match displays for coaches](spec/adr/0013-coaching-displays.md) | demand counts and reachable threat |
| [ADR-0014 Private match packages](spec/adr/0014-private-match-packages.md) | offline architecture |
| [ADR index](spec/adr/README.md) | all architecture decision records with their status |
| [ADR-0001](spec/adr/0001-canonical-25hz-clock.md) · [0002](spec/adr/0002-facing-direction-disambiguation.md) · [0003](spec/adr/0003-drs-core-separation.md) · [0004](spec/adr/0004-period-aware-playback-clock.md) · [0005](spec/adr/0005-chirality-consensus-facing.md) · [0006](spec/adr/0006-as-built-architecture.md) · [0007](spec/adr/0007-versioned-derived-tables.md) | individual decisions |
| [Architecture audit](architecture/ARCHITECTURE_AUDIT.md) | component register at the initial release (P0-01 snapshot of `de950bc`) |

## Research

Methods, metrics, experiments and how results may be worded.

| Document | Purpose |
|---|---|
| [08 Pose analytics](spec/08_POSE_ANALYTICS.md) | joints, quality gates, orientation, posture features |
| [09 Defensive metrics](spec/09_DEFENSIVE_METRICS.md) | DRS v0.3 and its components |
| [31 Reachability and awareness metrics](spec/31_REACHABILITY_AND_AWARENESS_METRICS.md) | reachability, interception, visual access, opportunity metrics |
| [10 Experimentation](spec/10_EXPERIMENTATION.md) | research programme, baselines, splits, leakage controls |
| [11 Experiment store](spec/11_EXPERIMENT_STORE.md) | the immutable `experiments/<id>/` record contract |
| [27 Analytical reporting](spec/27_ANALYTICAL_REPORTING.md) | claim ladder and case-study rule |
| [21 Definitions](spec/21_DEFINITIONS.md) | observed, derived, estimated and other terms |
| [Experiment registry](../experiments/registry.md) | every experiment with status and result |
| [Research notes](research/articles/README.md) | literature notes behind the demo physical-demand model ([physical demand](research/articles/2026-09-21_physical_demand_model.md), [SkillCorner viz tools](research/articles/2026-09-21_skillcorner_viz_tools.md)) |

## Development

How to set up, change, test and reproduce.

| Document | Purpose |
|---|---|
| [Agent workflow](development/AGENT_WORKFLOW.md) | **execution procedure**: intake, order of work, experiments, quality gates, evidence, reporting |
| [Project guide](development/PROJECT_GUIDE.md) | the full repository guide: data verification, store guarantees, analytics modules, all results, quality gates (the root `README.md` is the ≤ 1000-word competition summary) |
| [Quick start](development/QUICKSTART.md) | Windows launcher, rebuilds, optional local assets |
| [12 Naming and repository conventions](spec/12_NAMING_AND_REPO_CONVENTIONS.md) | the repository tree and naming rules |
| [14 Testing and validation](spec/14_TESTING_AND_VALIDATION.md) | test layers, validation gates, release gate |
| [15 Reproducibility](spec/15_REPRODUCIBILITY.md) | clean-room command sequence and provenance |
| [25 Git and release workflow](spec/25_GIT_AND_RELEASE_WORKFLOW.md) | branches, pull requests, commit messages, issues, CI/CD workflows, releases, freeze |
| [Contributing](../CONTRIBUTING.md) | the short contributor path: issues, branches, commits, gates |
| [Project wiki source](../wiki/Home.md) | the shorter guide published to the GitHub wiki by `wiki.yml` |
| [Delivery](../delivery/README.md) | task register guide and current blockers |
| [Baseline report](development/BASELINE_REPORT.md) | first clean-environment run (P0-02 snapshot) |
| [Repository consolidation](development/REPOSITORY_CONSOLIDATION.md) | 2026-10-10 cleanup: inventory, mapping, migration notes, evidence ([file inventory](development/FILE_INVENTORY_2026-10-10.md)) |

## Release

Competition compliance and readiness.

| Document | Purpose |
|---|---|
| [01 Competition rules](spec/01_COMPETITION_RULES.md) | the rules turned into engineering policy |
| [20 Submission checklist](spec/20_SUBMISSION_CHECKLIST.md) | items required before submission |
| [18 Risk register](spec/18_RISK_REGISTER.md) | risks and mitigations |
| [Release readiness](release/RELEASE_READINESS.md) | the checklist assessed with evidence (P8-01) |
| [Dependency licences](release/DEPENDENCY_LICENCES.md) | licence review of every installed and shipped dependency (P8-01) |
| [Changelog](../CHANGELOG.md) | user-visible changes per release; the release notes |
| [Security policy](../SECURITY.md) and [notice](../NOTICE.md) | private vulnerability reports; what the MIT licence covers |

## Archive

| Document | Why it is kept |
|---|---|
| [Roadmap, September 2026](archive/17_ROADMAP.md) | original phase plan (formerly spec 17), with a phase → task reconciliation against the live register |
| [UI repair notes](archive/UI_REPAIR_NOTES.md) | one repair of the pre-redesign workspace |
| [Original data design](archive/06_ORIGINAL_DATA_DESIGN.md) and [original API design](archive/23_ORIGINAL_API_DESIGN.md) | historical proposals, superseded by the implemented contracts |

The former agent contracts (`AGENTS_SPEC.md` and `19_AI_AGENT_PLAYBOOK.md`, both in
`docs/spec/`) were merged into `AGENTS.md` and the agent workflow. Their text is in Git
history (commit `549a634`).
