# Configuration and Secrets Specification

## Principle

Analytical choices are versioned configuration, not hidden constants. Secrets are
unnecessary for the public competition data path and must never be required for
basic reproduction.

## Configuration as built

Configuration lives in one file, `config/settings.json`, loaded by `app/config.py`
(scripts use `scripts/common.py::settings`).

| Section | Contents |
|---|---|
| `matches` | the two supported match ids |
| `database` | store path relative to the repository (`data/processed/defensive_twin.duckdb`) |
| `downloads` | upstream repository, **pinned revision**, pose dataset, resume and timeout |
| `processing` | batch size, tracking and pose rates, replace policy |
| `server` | host (localhost), port, open-browser flag |
| `research` | versioned research parameters, each block with its model version and provenance: `drs_version`, `facing_resolver` (facing_v2 gates), `reachability_display` (reach_xy_v1 calibration and its experiment source), `visual_access` (visual_access_v1), `ball` (interception_v1) |

`config/visual_assets.json` maps optional, user-supplied presentation assets (team
folders, logo files, name aliases) to SkillCorner ids. It is never read by analytics
(AGENTS.md §1.3).

There are no per-metric or per-experiment configuration files. An experiment
freezes its exact parameters in `experiments/<id>/params.json`, and `config_sha256`
in its `run.json` ties them to the run (spec 11). Command-line overrides are captured
in `run.json` (`command`). The originally planned `configs/*.yaml` hierarchy with
Pydantic validation was not built (ADR-0006).

## Rules

- A parameter that materially affects a result has a version label and a
  `provenance` note: an assumption, a calibration and its experiment, or an
  upstream fact.
- Changing such a parameter changes its version or creates a new experiment version.
  Never change a value silently.
- Degrees and radians are never mixed: names carry the unit (`_deg`, `_rad`).
- Weights are non-negative. Where they are combined, document whether they sum
  to 1 (spec 09).
- No personal absolute paths in committed configuration. Paths are relative to the
  repository root.

## Environment variables

None are required. If one is ever added, document it here, give it a safe default,
and never require it for the public data path.

## Secrets

The public open-data flow needs no secret. If optional services are added later:

- read secrets from the environment;
- document them, with empty values, in an example file;
- never commit `.env`;
- never write secrets into experiment manifests or logs. `download_data.py --pose-from`
  records only the transport type, not the supplied local path, filename, origin or URL.

`tools/repo_hygiene.py` and `tools/release_check.py` scan the tree and the full
history for tokens.
