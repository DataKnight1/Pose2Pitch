# exp_20261010_pose_coverage_v01 — Pose coverage, missingness and quality sensitivity

- **Protocol task:** P1-07 (EXP-001 / EXP-003 / EXP-009)
- **Status:** completed on both verified full archives, on clean commit `8047e90`
  (`run.json`). This is evidence. `smoke/` is an earlier run on the official sample
  and is flagged `not_evidence`.
- **Design:** fixed in the script docstring and `params.json` before the evidence run:
  - **Unit:** a *detected* tracking player-frame on the 200 ms grid. That is the only
    grid where 10 Hz tracking and 25 Hz pose both have samples, so the join is exact on
    `(match, period, player, timestamp_ms)` and nothing is interpolated.
  - **Pose present:** a measured observation with joints at that key.
  - **Strata:** match, period, team, attack-normalized pitch third, speed band,
    possession state and phase type.
  - **Sensitivity grid** on 50,000 seeded pose-present rows: facing_v2 joint gates of
    10–30 cm × disagreement thresholds of 60° / 90°.

## Results

| Quantity | Value |
|---|---|
| Detected player-frames (200 ms grid) | 620,277 |
| Pose coverage, overall | **98.3 %** (1925299: 98.0 %, 1996435: 98.6 %) |
| Coverage range across strata | 96.1 % (set plays) to 99.5 % (transition) |
| Ball out of play / in play | 97.1 % / 98.5–98.7 % |
| Speed bands 0–2 / 2–5 / > 5 m/s | 98.1 % / 98.6 % / 98.5 % |
| Pitch thirds (defensive / middle / attacking) | 98.1 % / 98.7 % / 97.8 % |
| Per-player coverage (62 players with ≥ 50 frames) | min 93.6 %, median 98.5 %, max 99.9 % |
| Pose entries present but without joints | 10,664 |
| facing_v2 resolved (default gates: 15 cm, 90°) | **97.5 %**; ambiguous 1.0 %, conflict < 0.01 %, unavailable 1.5 % |
| Resolved at 10 cm / 20 cm / 30 cm (90°) | 88.7 % / 99.2 % / 99.8 % |
| Usable joint groups (p90 gate) | torso orientation 96.0 %, head 95.7 %, stance 66.5 %, lower body 64.5 % |
| Observations with ≥ 1 joint above the 15 cm p90 gate | 100 % (which joints is not broken down here); bilateral segment asymmetry 2.6 % |

## Interpretation and limits
- **Coverage is near-complete *for detected players*.** Missingness is small and close
  to uniform across the strata tested. The largest dips are set plays (96.1 %) and
  ball out of play (97.1 %), both plausibly camera-framing effects.
- **This is not coverage of all tracked frames.** Tracking marks 58 % (1925299) and
  66 % (1996435) of player-frames as *detected*. The rest are extrapolated and only
  rarely have a measured pose observation: 2.7 % and 1.5 % on the 200 ms grid, by a
  read-only check outside this experiment's unit (query below; 5,956 / 222,111 and
  2,453 / 163,848 extrapolated player-frames). Pose analyses therefore apply
  essentially to camera-visible players.
  Its missingness relative to *all* players follows the broadcast camera, not the
  football.
- Torso and head features are usable in about 96 % of observations. Lower-body
  features (knees, stance) only in about 65 %. Analyses that depend on them inherit
  that extra missingness.
- facing_v2 resolution depends strongly on the joint gate (88.7 % at 10 cm, 97.5 % at
  15 cm). The default stays at 15 cm (ADR-0005). Pose results should be read as
  conditional on that gate.

## Reproducing the extrapolated-frame figure (read-only, not part of the experiment run)

```sql
WITH g AS (SELECT match_id, period, player_id, timestamp_ms, is_detected FROM tracking_players
           WHERE period IS NOT NULL AND timestamp_ms % 200 = 0),
     p AS (SELECT DISTINCT match_id, period, player_id, timestamp_ms FROM pose_skeletons
           WHERE joints_json IS NOT NULL AND joints_json <> 'null')
SELECT g.match_id, g.is_detected, COUNT(*) AS n, COUNT(p.player_id) AS with_pose
FROM g LEFT JOIN p USING (match_id, period, player_id, timestamp_ms)
GROUP BY ALL ORDER BY ALL;
```
