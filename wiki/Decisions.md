# Decisions

Architecture decision records (ADRs) record why something was decided, including
decisions that were later superseded. An ADR's body is not rewritten when its decision
is superseded: a later ADR supersedes it, and the
[ADR index](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/README.md)
notes how far the decision was realized.

A change that affects architecture, synchronization, metric semantics, score weights or
persistent storage needs an ADR
([AGENTS.md](https://github.com/DataKnight1/Pose2Pitch/blob/main/AGENTS.md) section 4.4).
ADRs written before 2026-10-10 cite AGENTS.md rules by their former numbers; the
mapping is at the end of AGENTS.md. Experiment records are listed on
[Experiments](Experiments).

## All ADRs

| ADR | Status | Decision | Consequence for contributors |
|---|---|---|---|
| [0001: Use a 25 Hz canonical analysis clock](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0001-canonical-25hz-clock.md) | Proposed | Use `(match_id, period, timestamp_ms)` as the canonical synchronization key and materialize player analytics at 25 Hz, interpolating XY only within a bounded gap and keeping source frames and interpolation flags. | The key was adopted (refined by 0004) but the 25 Hz table was not built (0006), so join pose to tracking by timestamp where needed. |
| [0002: Resolve body facing conservatively](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0002-facing-direction-disambiguation.md) | Proposed | Resolve the 180° sign of the shoulder/hip axis from head/nose geometry, then high-speed movement, then temporal continuity, and return an ambiguous or null facing rather than guess. The resolver order is superseded by 0005; the conservative principle is retained. | The UI and every analysis must handle an unknown orientation. |
| [0003: Separate DRS-core from context-enriched scores](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0003-drs-core-separation.md) | Proposed | `DRS-core` uses tracking and pose only; a score that includes dynamic-event context is `DRS-context` and is excluded from evaluations whose outcome reuses those context fields. | Label the two variants clearly, and use DRS-core or raw pose features in headline "pose adds value" experiments. |
| [0004: Period-aware keys and a derived playback clock](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0004-period-aware-playback-clock.md) | Accepted | The analytical key is `(match_id, period, timestamp_ms)` everywhere, because the match clock repeats across periods; a single timeline uses a DERIVED playback clock, `clock_ms`, with per-period offsets in multiples of 200 ms. Refines 0001. | Never key on `timestamp_ms` alone or rewrite it; pass `period` to the API and use `(period, timestamp_ms)` for every analytical request, `clock_ms` only to drive the timeline. |
| [0005: Chirality-consensus facing resolver (facing_v2)](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0005-chirality-consensus-facing.md) | Accepted (EXPERIMENTAL metric; thresholds provisional) | Torso facing comes from left/right shoulder and hip chirality with a label-free head check, each gated on `p90_mae_cm` ≤ 15 cm; it is `resolved` only with at least two consistent signals. Ball position and movement direction are never inputs. Supersedes the resolver hierarchy of 0002. | Facing is null unless resolved and stays EXPERIMENTAL; ball or movement direction must never choose its sign, which would make the DRS and the facing–movement research features circular. |
| [0006: As-built architecture (vanilla JavaScript + DuckDB)](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0006-as-built-architecture.md) | Accepted | The shipped stack is authoritative: FastAPI, one DuckDB store, flat `app/` modules and vanilla ES-module JavaScript with vendored Three.js. React and `pnpm` are not adopted, and DuckDB tables replace the planned Parquet feature store until a measured performance need exists. Supersedes the September 2026 design in specs 05, 07, 12, 13, 15 and 24. | Follow the as-built layout, add no Node/npm tooling, and write browser tests with Python Playwright. |
| [0007: Versioned derived tables in the processed store with a lineage catalog](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/0007-versioned-derived-tables.md) | Accepted | Derived tables (`event_window`, `player_kinematics_10hz`, `pose_features_25hz`) live in the processed DuckDB store with `metric_version` and `pipeline_version` on each row and the rest of the lineage in the `derived_tables` catalog; Parquet is an export format only. | A changed definition must bump the metric version: versions coexist, and a run with changed inputs fails with `VersionConflict` unless `--replace` is given. |

## Adding an ADR

Copy the template in the
[ADR index](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/adr/README.md)
to `docs/spec/adr/` as `NNNN-short-kebab-title.md`, with a status of Proposed, Accepted
or Superseded. Add a row to the index and a link in the
[documentation index](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/README.md):
`python tools/check_docs.py` fails if an ADR is missing from the ADR index or a document
is not linked from the documentation index. To change a decision, write a new ADR that
supersedes the old one; do not rewrite the old body.
