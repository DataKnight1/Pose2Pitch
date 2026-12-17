# Demo Performance And Risk Model

## Purpose

Provide a whole-match review layer for physical demand, pose quality, and
non-medical risk/anomaly flags. This is a demo model for clip triage and
exploration, not an injury prediction model.

## Data Scope

Allowed inputs:

- SkillCorner XY tracking from `tracking_players`;
- SkillCorner ball possession fields from `tracking_ball`;
- derived pose metrics from `pose_metrics`;
- player/team dimensions from the processed DuckDB store.

Disallowed inputs:

- external medical records;
- external match video;
- external workload, GPS, or event datasets;
- optional player photos/logos.

## Tracking Step Policy

Derived physical-load samples use adjacent observations for the same
`match_id`, `player_id`, and `period`.

Valid steps must satisfy:

```text
0.05 <= dt_s <= 0.25
0 <= speed_mps <= 12.0
```

The speed cap is a sanity filter for demo reporting, not a claim that faster
football speeds are impossible.

## Physical Metrics

All metrics are `DERIVED`.

```text
distance_m
distance_p90_m
high_intensity_distance_m      speed >= 5.5 m/s
high_intensity_distance_p90_m
sprint_distance_m              speed >= 7.0 m/s
sprint_distance_p90_m
high_intensity_count
sprint_count
max_speed_mps
psv99_mps                      99th percentile of valid speed samples
high_accel_count               acceleration >= 3.0 m/s^2
high_decel_count               acceleration <= -3.0 m/s^2
accel_load
tracking_detection_rate
```

Per-90 values use valid tracking sample time, not raw lineup minutes.

## Pose Metrics

Pose summary metrics are `DERIVED` from observed pose rows only.

```text
pose_coverage_pct
avg_pose_confidence
avg_pose_error_cm
p90_pose_error_cm
avg_trunk_lean_deg
p95_trunk_lean_deg
avg_stance_width_m
avg_knee_angle_deg
```

Missing pose remains missing. Pose coverage is computed against expected 25 Hz
coverage over the player's valid tracking sample time.

## Demo Monitoring Score

Metric version: `demo_physical_risk_v0_1`

The score is an `EXPERIMENTAL` triage score using within-match percentiles:

```text
0.25 distance_p90_percentile
0.25 high_intensity_distance_p90_percentile
0.20 sprint_count_p90_percentile
0.20 accel_decel_count_p90_percentile
0.10 posture_proxy_percentile
```

Missing components are omitted and weights are re-normalized. The score must be
displayed with its components and limitations.

Players with less than 15 valid tracking minutes receive components and
`SMALL_SAMPLE` flags, but their headline `demo_risk_score` is `null`.

## Flags

Flags are deterministic review prompts:

- `HIGH_LOAD_OUTLIER`
- `SPRINT_SPIKE_DEMO`
- `ACCEL_DECEL_STRESS`
- `LOW_POSE_COVERAGE`
- `LOW_POSE_CONFIDENCE`
- `POSTURE_PROXY_OUTLIER`
- `SMALL_SAMPLE`

Flags do not mean the player is injured or will become injured. The moment-by-moment
limb signal on the match page is a separate rule, `body_load_v1` ([spec 34](34_MATCH_LAYERS.md)).

## Sources behind the thresholds and wording

General methods only, no football observations: work on high-speed running in football
([2023](https://www.frontiersin.org/journals/sports-and-active-living/articles/10.3389/fspor.2023.1116293/full),
[2026, with injury](https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2026.1798241/full)),
[locomotor demands from broadcast tracking](https://arxiv.org/abs/2001.07692) and
[workload and injury risk](https://www.mdpi.com/1660-4601/19/20/13237).

## Running posture and physical demands on Match (running_posture_v1)

DERIVED, descriptive. Use the same valid XY steps as the review, including extrapolated positions.
HSR covers [5.5, 7) m/s. Its displayed distance is high intensity minus sprint distance
from the rounded review fields. Sprint covers [7, 12] m/s. Acceleration and deceleration
counts on Match use demand_samples_v1 (DERIVED). Count each valid acceleration > +3.5 m/s²
or < −3.5 m/s² respectively, including consecutive samples. Round acceleration to nine decimals before comparing to avoid floating-point noise at equality. Exclude equality. Use the same
velocity differences and valid steps as the review. Missing valid steps give null counts.
The review score retains its original inclusive ±3.0 inputs, as do the legacy fields above.
Team comparisons sum available player values with valid steps, independent of roster filters.
Absent distances remain unavailable.

For each step in either band take the nearest pose_metrics observation within 20 ms of its
end for the same match, player and non-null period. Break ties by earlier time then source
observation. Exclude missing angles and missing or low pose confidence (<50 on the existing
0–100 mean joint p90 error scale). Require both knees. Bin trunk lean from vertical and
180° minus mean internal knee angle separately by flooring to 10° multiples. Count joint
bins by sample within each speed band. Report the most frequent pair, ties by earliest
period and time, and the first measured example in the winning bin. Show usable and total
steps, modal count and example confidence. No extrapolation of missing poses. This is a
sample distribution subject to camera coverage and tracking noise. It has no predictive claim.
