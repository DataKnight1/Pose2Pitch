# Data and lineage

## Sources: official SkillCorner data only

| Match | Fixture |
|---:|---|
| 1925299 | Brisbane Roar v Perth Glory |
| 1996435 | Sydney FC v Adelaide United |

- **SkillCorner Open Data** at the revision pinned in `config/settings.json`: match
  metadata, tracking at 10 Hz, Dynamic Events and phases of play. Tracking is checked
  against its Git-LFS SHA-256; small files can also be checked against their git blob
  ids (`--upstream-clone`).
- **SkillCorner body pose** (Hugging Face `SkillCorner/opendata-bodypose`): 3D joints at
  25 Hz with a per-joint error estimate (`p90_mae_cm`), checked against the upstream
  manifest.

No video, external tracking, event or scouting data is used, and raw data never enters
Git (`tools/repo_hygiene.py` enforces this). Optional player photos and club logos are
display-only, gitignored and never used in analysis. The rules are in
[AGENTS.md](https://github.com/DataKnight1/Pose2Pitch/blob/main/AGENTS.md) and
[spec 01](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/01_COMPETITION_RULES.md).

## What the store guarantees (contract v2)

- **Period-aware time.** The match clock repeats from 45:00 in both halves, so every key
  is `(period, timestamp_ms)`. Tracking (10 Hz) and pose (25 Hz) are joined by
  timestamp, never by frame number.
- **Missing stays missing.** No fabricated timestamps and no pose interpolated across
  gaps; EPV and pressure stay null outside player possessions.
- **Full-resolution pose.** Every source frame and player entry is retained, including
  null joints and per-joint uncertainty, and an audit reconciles the store with the
  archive.
- **Lineage.** `source_files` records each input's role and hash; derived tables record
  their inputs, parameters and code commit.

Details: [data contracts (spec 06)](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/spec/06_DATA_CONTRACTS.md)
and the [source audit](https://github.com/DataKnight1/Pose2Pitch/blob/main/docs/data/SKILLCORNER_DATA_AUDIT.md).

## Lineage labels

| Label | Meaning |
|---|---|
| `SOURCE` | Copied from a SkillCorner file |
| `NORMALIZED` | Type, unit or time normalization only |
| `DERIVED` | A deterministic derived feature |
| `EXPERIMENTAL` | An unvalidated research metric or heuristic |

Every derived metric is versioned (`metric_version`) and carries a quality or
confidence field where relevant. Body facing from a shoulder or hip axis has a 180°
ambiguity, so facing stays unresolved unless the resolver's signals agree.
