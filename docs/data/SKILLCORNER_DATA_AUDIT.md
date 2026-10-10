# SkillCorner Data Audit (P0-03)

- Audit date: 2026-10-10
- Pose2Pitch revision audited: `de950bc3772b4fd5539d18d28baf2bf7b377dfe4` (`main`)
- Upstream revision: `SkillCorner/opendata@4340d274572876239c154c90bc507a9b3250a656`
  (2026-09-14, "Refresh four matches to dynamic events v3")
- Method: shallow clone of the upstream repository (LFS payloads skipped), tracking
  fetched from `media.githubusercontent.com` at the pinned commit, every claim below
  re-derived from the files with the commands recorded in
  [`docs/development/BASELINE_REPORT.md`](../development/BASELINE_REPORT.md).

Lineage labels follow `AGENTS.md`: SOURCE, NORMALIZED, DERIVED, EXPERIMENTAL.

## 1. Inventory and integrity

| File | Bytes | SHA-256 | Integrity evidence |
|---|---:|---|---|
| `1925299_match.json` | 28,396 | `f4345b32c0fdd7c9990df70050b3a74f57b1992cf762e20f2a4d309bd2fba7d2` | pinned Git blob |
| `1925299_tracking_extrapolated.jsonl` | 97,091,519 | `48528be40ad82fa3e2b232e1af8d311705f7d6d119925ef199d2b59ea36fd3c9` | **equals upstream Git-LFS pointer oid and size** |
| `1925299_dynamic_events.csv` | 5,043,601 | `2557acbdcba6547d764b9f7c277c3d7e81a4d58692d6c20c2bfa28625ae0cce3` | pinned Git blob |
| `1925299_phases_of_play.csv` | 131,104 | `a1682a736a9cf1c311cb799f0a949f7e023dca4ebaa9dd294b138e8929271274` | pinned Git blob |
| `1996435_match.json` | 27,830 | `f54179645d3c3f308a7094086283277f2a7c99da5f3919302e622cbd82f9d065` | pinned Git blob |
| `1996435_tracking_extrapolated.jsonl` | 88,634,016 | `f42764d8bde290e8f738fa21141cadbed75408314b0b337bbf1d5a3444540a02` | **equals upstream Git-LFS pointer oid and size** |
| `1996435_dynamic_events.csv` | 4,964,532 | `379e5bbd90df47d2358a2bfc5b741f7626b934db780ff33d3337a8b1d5efc87c` | pinned Git blob |
| `1996435_phases_of_play.csv` | 120,335 | `ff7ed406c900ad98bd48b6b9913e088c40bf176a3915f061430c1af7405ccb09` | pinned Git blob |
| `bodypose/sample_1925299_phase406.jsonl.gz` | 1,926,895 | `eb10f537c5c3b3c80018d5670f16cb788b14a3529d0be0b36a077bd1b41aeb4a` | pinned Git blob |
| `bodypose/MANIFEST.json` | 1,278 | `2e82e7b72e6e8cfd562fe5a706ac6fc4eabee93e97e8256b1bfb1587fbc84224` | pinned Git blob |
| HF `raw/1925299.jsonl.zip` | 623,408,231 (manifest) | `0415665098d594fb5681815000f7a6312037788a3237910a9f41bb8de5c336a0` (manifest) | **not acquired — host denied** |
| HF `raw/1996435.jsonl.zip` | 644,327,811 (manifest) | `64bcab2be9776172d062521d9a97e0e6f391fc9cacb331f9e42a6fe88cf8434b` (manifest) | **not acquired — host denied** |

**Blocker.** `huggingface.co` is denied by this execution environment's egress
policy (HTTP 403 on CONNECT). The two full body-pose archives therefore could not be
acquired or verified in this session. Every full-match pose result in this
repository remains *pending data*. Only the official 309-frame sample was available.

**Upstream facts that the downloader must use (P1-02):**

1. `data/bodypose/MANIFEST.json` publishes `size_bytes` and `sha256` for both
   archives. The current downloader does not read it, and only spot-checks the first
   1 KB of one zip member before reusing an archive.
2. The tracking files are Git-LFS objects; the pointer text served by
   `raw.githubusercontent.com` contains the authoritative `sha256` oid and size.
   The current downloader does not verify tracking at all and hashes only the small
   files.
3. The current downloader follows the moving branch `master`; experiments require a
   pinned commit.

## 2. Tracking (10 Hz)

| Fact | 1925299 | 1996435 | Status |
|---|---|---|---|
| Rows | 61,301 | 57,621 | |
| Frames strictly increasing, unit step | yes | yes | OK |
| Rows with `period = null` (no players, no timestamp) | 19: frames 0–9 and 30241–30249 | 19: frames 0–9 and 28021–28029 | pre-kick-off and half-time gap |
| Period 1 frames / clock | 10–30240, `00:00:00.00`–`00:50:23.00` | 10–28020, `00:00:00.00`–`00:46:41.00` | |
| Period 2 frames / clock | 30250–61300, `00:45:00.00`–`01:36:45.00` | 28030–57620, `00:45:00.00`–`01:34:19.00` | |
| `timestamp` is per-period regular | `start + (frame − start_frame)·100 ms`, 0 deviations | same | OK |
| Distinct `timestamp_ms` occurring in **both** periods | **3,231** (5 min 23 s) | **1,011** (1 min 41 s) | **DEFECT D1** |
| Players per frame (median / max) | 22 / 22 | 22 / 22 | |
| Player rows `is_detected = true` | 57.9 % | 65.8 % | remainder extrapolated |
| Ball `is_detected = true` (in-period frames) | 63.0 % | 60.2 % | |

`timestamp` is the **match clock** (period 2 restarts at 45:00). DuckDB's
`read_ndjson` types it as `TIME`, so the existing ingestion's
`epoch(timestamp)*1000` is numerically correct, but `timestamp_ms` is not unique
within a match.

**D1 — period-ambiguous time keys (confirmed, high severity).**
`app/services.py::tracking_segment` filters and groups by `timestamp_ms` only. In the
overlap window it merges first-half stoppage-time players with second-half players
into one frame object (up to 44 players), and `frameAt` in `web/js/playback.js`
assumes one monotonic scalar. `_nearest_tracking_timestamp`, `event_context` and the
player timeline have the same ambiguity. The null-period rows are additionally given
`timestamp_ms = frame*100`, which collides with period 1 (`frame*100` is also wrong
in period 2). `docs/spec/06_DATA_CONTRACTS.md` already requires the key
`(match_id, period, timestamp_ms)`; the implementation does not honour it.

## 3. Match metadata

- Pitch: 105 × 68 m for both matches.
- `home_team_side` is per period: 1925299 `["right_to_left", "left_to_right"]`,
  1996435 `["left_to_right", "right_to_left"]`.
- `match_periods` gives `start_frame`/`end_frame` per period; these equal the
  tracking boundaries above.
- Players carry `playing_time.by_period[].start_frame/end_frame`, which are
  unambiguous. `start_time`/`end_time` strings are match-clock and inherit D1.

**D2 — own goal assumed fixed (confirmed, high severity).**
`player_snapshot` sets the home team's own goal to `(-L/2, 0)` in both halves.
In 1925299 the home team attacks right-to-left in period 1, so its own goal is at
`(+L/2, 0)`. Goal-side status, distance/bearing/orientation to own goal are mirrored
for one half of each match (period 1 of 1925299 and period 2 of 1996435 for the
home side; the converse for the away side).

## 4. Dynamic Events (v3)

- 322 columns; four `event_type` values: `passing_option`, `player_possession`,
  `on_ball_engagement`, `off_ball_run` (1925299: 2,734 / 1,054 / 936 / 498).
- `event_id` unique per match (0 duplicates); `frame_end >= frame_start` always.
- Time columns `time_start`/`time_end` are `MM:SS.f` match clock (period 2 starts at
  45:xx), so they inherit D1. `frame_start`/`frame_end` are tracking frames and
  globally unambiguous; upstream tutorials join events to tracking on `frame`.
- EPV and pressure/difficulty families are populated **only** on
  `player_possession` (verified: 0 non-null values on the other three types;
  1,002/1,054 possession rows carry `possession_epv_total`). They must stay null,
  never zero, elsewhere.
- **Coordinates are attack-normalized.** `x_start/y_start` equal tracking XY for
  rows with `attacking_side = left_to_right` (median 0.17–0.20 m) and equal
  `(-x, -y)` for `right_to_left` (median 0.15–0.17 m after un-mirroring;
  2,051 possession rows across both matches). This is what the upstream README
  means by "require adjustment". 3 rows in 1996435 have null start XY.
- The stored table `dynamic_events` drops `period`, `event_id`, `frame_end` and
  `attacking_side` into the raw JSON only, so period-aware joins are impossible
  without re-parsing. **D3** (medium).

## 5. Phases of play

- 1925299: 252 + 231 phases; 1996435: 242 + 200.
- Defined only while the ball is in play. `time_*` are match clock (D1 applies).
- **Anomaly A1:** 1925299 phase 251 is labelled period 1 but `frame_end = 30326`
  lies in period 2 (period 2 starts at 30250); 1996435 phase 241 likewise ends at
  frame 28093 (period 2 starts at 28030). Consumers must clip a phase to its
  period's frame range and flag it, not silently attach second-half frames.

## 6. Body pose (official sample only)

`sample_1925299_phase406.jsonl.gz`: 309 frames, pose frames 124487–124795,
period 2, clock `01:17:34.48`–`01:17:46.80`, 9,888 player entries.

| Check | Result |
|---|---|
| Joint names | exactly the 29 documented names; joint objects contain only `xyz`, `p90_mae_cm` |
| `joints` null | 4,935 / 9,888 entries; every entry with joints has all 29 |
| Pose frame step / clock step | always 1 frame / 40 ms |
| `(is_detected, has_joints)` | (T,T) 4,953 · (F,F) 4,915 · (T,F) 20 · (F,T) 0 |
| Exact alignment (`pose_frame % 5 == 0`) | 62 frames; pose and tracking `timestamp` identical (0 ms) and same period |
| Pose-file player XY vs tracking-file XY (same frame) | median 0.36 m, max 3.59 m (n = 1,364) |
| `midHip` XY vs **tracking** XY | median 0.33 m, p90 0.68 m, max 2.39 m |
| `midHip` XY vs **pose-file** XY | median 0.086 m, p90 0.146 m, max 0.39 m |
| `is_detected` disagreement pose vs tracking | 0 / 1,364 |
| `midHip` z | 0.01–1.16 m (relative geometry only) |
| Shoulder width (XY) | median 0.374 m; 5 / 4,953 outside upstream gate 0.15–0.60 m |
| Median `p90_mae_cm` | neck 5.0, shoulders 5.6–5.7, head 6.7–7.3, hips 7.3–7.8, knees 9.6–9.9, ankles 12.5, feet 15, hands 12–16.5 |

Consequences:

1. Timestamps plus explicit period context align pose and tracking exactly, and are
   consistent with the documented `pose_frame = 2.5·tracking_frame` relationship.
2. **The pose file's XY is a different position estimate from the tracking file's
   XY.** Joint geometry agrees with the pose-file XY, not the tracking-file XY.
   Pose-relative features must use the pose file's own coordinates; combining pose
   joints with tracking XY introduces ~0.3 m of systematic disagreement.
3. Upstream documentation inconsistency: the README example record shows frame
   124487 at `"00:49:47.48"`; the actual sample has `"01:17:34.48"` for that frame.
   The file is authoritative.
4. The upstream orientation helper (`src/features/pose_orientation.py`) defines
   facing as the *labelled* left→right shoulder axis rotated by +90°. Joint
   chirality is therefore a direction signal. See §7.

## 7. Facing-direction evidence (feeds ADR-0005)

On the sample, using forward = rot+90(right − left):

| Comparison | n | median Δ | Δ < 45° | Δ > 135° |
|---|---:|---:|---:|---:|
| shoulder chirality vs hip chirality | 4,953 | 12.2° | 99.9 % | 0.0 % |
| shoulder chirality vs label-free head direction (nose − ear midpoint) | 4,953 | 17.1° | 98.2 % | 0.0 % |
| shoulder chirality vs movement direction (speed ≥ 4 m/s) | 1,079 | 13.3° | 93.3 % | 1.1 % |

All three pose signals come from one estimator; a whole-body front/back confusion
would fool them together and cannot be detected from pose alone. This is internal
consistency on one 12.3 s phase, not validation.

**D4 — circular and silent facing resolution (confirmed, high severity).**
`resolve_body_facing` (a) discards chirality (`facing_axis_deg` folds to 0–180°),
(b) falls back to "ball proximity" — choosing the facing that points at the ball —
whose output is then scored as *alignment to the ball* by the DRS orientation
component (circular), and (c) returns a numeric `facing_deg` for
`unresolved_axis`, violating AGENTS.md rule 7.

## 8. Other implementation findings

- **D5 (medium):** DRS v0.1/0.2 includes `pose_confidence` as a weighted component
  and silently renormalizes weights over available components, contradicting
  `09_DEFENSIVE_METRICS.md` §8 ("keep score and confidence separate", "never
  silently reweight").
- **D6 (low):** `web/assets/teams/*/players/.gitkeep` are not committed, so a fresh
  clone fails `tests/test_static_contract.py`.
- The tracking/pose tables do not record `source_revision` or file hashes
  (`02_SOURCE_REGISTRY.md` lineage fields). **D7** (medium).
- Pose ingestion parses `timestamp` with `parse_timestamp_ms` correctly for the
  `HH:MM:SS.ff` format observed.

## 9. Resolution tracking

| ID | Defect | Resolution |
|---|---|---|
| D1 | period-ambiguous time keys | ADR-0004 playback clock; period-aware API; see `EXECUTION_RECORD.md` |
| D2 | fixed own-goal side | period-aware attacking direction from `home_team_side` |
| D3 | events lose period/frame_end/attacking side | event table v2 columns |
| D4 | circular / silent facing | ADR-0005 chirality-consensus resolver |
| D5 | DRS confidence-as-component, silent reweighting | DRS v0.3 |
| D6 | missing `.gitkeep` | committed |
| D7 | missing source revision/hashes | verified inventory manifest |
| A1 | phase crosses period boundary | clipped + flagged in event-context layer |
| — | HF pose archives unavailable | **blocked on environment network policy** |
