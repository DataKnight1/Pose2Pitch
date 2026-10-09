# Physical Demand And Demo Risk Model Notes

Date: 2026-09-21

Model ID: `demo_physical_risk_v0_1`

## Sources

- SkillCorner Open Data repository:
  https://github.com/SkillCorner/opendata
- SkillCorner Open Data visualization article:
  https://www.skillcorner.com/us/articles/skillcorner-open-data-1-data-visualization
- High-speed running and sprinting in professional adult soccer, systematic
  review:
  https://www.frontiersin.org/journals/sports-and-active-living/articles/10.3389/fspor.2023.1116293/full
- High-speed running and injury risk in soccer, systematic review:
  https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2026.1798241/full
- Estimating locomotor demands during team play from broadcast-derived tracking
  data:
  https://arxiv.org/abs/2001.07692
- A systematic review of workload and injury risk in professional male soccer:
  https://www.mdpi.com/1660-4601/19/20/13237

## Evidence Boundary

The local data contains only the two pose-enabled SkillCorner matches plus any
synthetic demo rows in the processed database. That is enough for descriptive
whole-match workload and pose-quality summaries. It is not enough to train or
validate an injury prediction model.

The dashboard therefore exposes non-medical monitoring indicators:

- physical load outliers inside the selected match;
- sprint and high-speed-running exposure;
- acceleration/deceleration exposure;
- low pose coverage or confidence;
- posture-proxy outliers from observed 3D pose.

These indicators can help an analyst choose clips to review. They must not be
read as diagnosis, medical advice, or validated injury risk.

## Metric Choices

SkillCorner's own physical glossary and articles commonly describe:

- total distance;
- high-intensity distance above 5.5 m/s;
- sprint distance above 7.0 m/s;
- high-intensity and sprint activities;
- PSV-99 rather than raw maximum speed for peak-speed profiling;
- per-90 normalization for player comparison.

The systematic-review literature shows that HSR/sprint thresholds vary
substantially across sex, age, competition, and provider methodology. This demo
uses fixed absolute thresholds only because the open-data matches do not include
individual maximal sprint-speed references.

## Demo Model

For each player-match:

1. Use valid 10 Hz tracking steps only when `dt_s` is between 0.05 and 0.25 and
   speed is between 0 and 12 m/s.
2. Derive distance, high-intensity distance, sprint distance, high-intensity
   count, sprint count, PSV-99, max speed, high acceleration count, high
   deceleration count, and acceleration load.
3. Normalize volume metrics per 90 minutes using valid tracking sample time.
4. Join pose aggregates: coverage, average confidence, average/p90 error,
   average trunk lean, p95 trunk lean, stance width, and knee-angle proxy.
5. Compute within-match percentiles for load indicators.
6. Generate review flags from transparent rules, not a learned classifier.

The score is a triage score:

```text
demo_risk_score =
  0.25 distance_p90_percentile
  0.25 high_intensity_distance_p90_percentile
  0.20 sprint_count_p90_percentile
  0.20 accel_decel_count_p90_percentile
  0.10 posture_proxy_percentile
```

Missing components are omitted and the remaining weights are re-normalized. The
response keeps the component percentiles separate so the user can see why a
player was flagged.

