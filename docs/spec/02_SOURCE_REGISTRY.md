# Source Registry and Precedence

## Precedence

When sources disagree, use this order:

1. **Latest official Analytics Cup rules/clarification from organisers**
2. **SkillCorner data-specific documentation shipped with `SkillCorner/opendata`**
3. **SkillCorner repository code/helpers and manifests**
4. General library documentation
5. Project assumptions/heuristics

A project assumption must never silently override an official data contract.

## S01 — Analytics Cup 2.0 competition snapshot

**Type:** competition rules supplied by participant  
**Use:** eligibility, allowed data, submission format, judging criteria, dates, open-source requirements.  
**Critical constraints:** only competition/prior Cup data; no additional video/tracking/event data; reproducible without proprietary software; public open-source repository.

Keep the participant-supplied snapshot outside the production package or in a private planning folder if redistribution rights are uncertain. Capture rule clarifications as ADRs with date and source.

## S02 — SkillCorner Open Data repository

**Repository:** `https://github.com/SkillCorner/opendata`  
**Use:** authoritative competition dataset structure, tutorials, loading helpers, match files, tracking/event/phase documentation links.

Important documented facts:

- tracking frame data at 10 fps;
- pitch coordinates in metres, origin at pitch centre;
- per-frame ball, possession, camera-projection and player records;
- 3D pose for two matches;
- raw tracking may contain errors and should be smoothed/controlled appropriately.

## S03 — Body Pose documentation

**Path:** `data/bodypose/README.md` in `SkillCorner/opendata`  
**Dataset:** `https://huggingface.co/datasets/SkillCorner/opendata-bodypose`

Authoritative facts:

- 29 joints per player;
- 3D coordinates;
- 25 fps;
- `p90_mae_cm` uncertainty per joint;
- body pose only for detected players;
- pose and XY tracking generated separately and may have small misalignments;
- Z position is reliable relative to player centroid but not necessarily as an absolute pitch Z coordinate;
- `pose_frame = 2.5 * tracking_frame`;
- full pose files are large and should be streamed.

## S04 — Match metadata

**Path pattern:** `data/matches/{match_id}/{match_id}_match.json`

Use for:

- teams;
- team acronyms;
- kit colours;
- score;
- pitch/match periods;
- players;
- player numbers;
- roles/positions;
- line-up and playing-time intervals.

This is the allowed source for player display names and kit colour styling.

## S05 — Tracking data

**Path pattern:** `data/matches/{match_id}/{match_id}_tracking_extrapolated.jsonl`

Use for:

- player XY;
- ball location;
- possession;
- detected/extrapolated state;
- image projection polygon;
- match timestamp and period.

## S06 — Dynamic events

**Path pattern:** `data/matches/{match_id}/{match_id}_dynamic_events.csv`

Use only documented columns. Relevant families include:

- EPV;
- overall pressure;
- reception difficulty;
- space constraint;
- time to impact;
- passing option ease.

Do not invent event labels not present in the file or documented derivations.

## S07 — Phases of play

**Path pattern:** `data/matches/{match_id}/{match_id}_phases_of_play.csv`

Use for attacking/defending phase context when the ball is in play.

## S08 — Tutorials and helper code

Use the repository's body-pose tutorial and `src/data/pose_loading.py` as implementation references. Reuse general-purpose helper logic where its licence permits, but preserve attribution.

## Source lineage fields

Every materialized analytical table should contain where applicable:

```text
source_match_id
source_file_role
source_revision
pipeline_version
metric_version
generated_at_utc
```

For external library methods, cite the library in code/docs, not as a football-data source.
