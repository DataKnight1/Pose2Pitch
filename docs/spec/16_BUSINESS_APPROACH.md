# Business and Practitioner Approach

## Problem

Tracking analytics usually describes **where** a defender is. Coaches also care about **how the defender is prepared to react**: body orientation, stance, movement direction, ability to see ball and threat, and how these evolve under pressure.

## Product thesis

3D pose can add a missing “orientation and readiness” layer to existing tracking workflows. Defensive Twin demonstrates this through an interpretable digital twin rather than a black-box score alone.

## Target users

### Tactical analyst

Needs searchable moments and explainable metrics for opposition/self review.

### Defensive coach

Needs video-like context without reading raw data; wants body-shape and positioning concepts surfaced in football language.

### Sports analytics researcher

Needs reproducible geometry, confidence handling and benchmark experiments.

### Data provider / tooling ecosystem

Needs reusable open-source modules that demonstrate how pose and tracking can be combined.

## Value proposition

```text
Tracking only: where + speed + spacing
Pose layer:     facing + stance + readiness
Context:        pressure + phase + event
Product:        interpretable defensive behaviour
```

## Practitioner workflow

1. filter event/phase;
2. rank moments by high/low DRS or disagreement between tracking-only and pose-aware interpretation;
3. inspect reconstruction;
4. review component explanations;
5. export a small report/screenshot with timestamp and definitions;
6. discuss coaching interpretation.

## Differentiation

Not “another tracking dashboard.” Key differentiators:

- 3D pose integrated into football context;
- uncertainty explicitly surfaced;
- benchmark against tracking-only information;
- synthetic digital twin that is reproducible from open data;
- open-source metric and pipeline.

## Open-source strategy

Competition submission remains open-source in perpetuity as required. Post-competition value can still arise through:

- contributions to an existing sports analytics package;
- reusable Python package for pose/tracking feature engineering;
- consulting/integration services;
- hosted convenience layer built around the open core, subject to data licences;
- research/education tooling.

Do not design a future commercial plan that requires closing the submitted source code.

## Success metrics for the product demo

- analyst can identify a useful defensive moment in <60 seconds;
- selected metric is explainable from visible components;
- pose-quality caveat is obvious;
- one click compares tracking-only vs pose-aware interpretation;
- an external developer can reproduce the case study.

## Communication narrative for judges

1. **Problem:** XY location can make two defenders look equivalent.
2. **New data:** 3D pose exposes orientation and stance.
3. **Method:** confidence-aware geometry + defensive context.
4. **Evidence:** pose-aware features add explanatory/predictive information in controlled experiments.
5. **Product:** interactive digital twin makes that contribution usable.
6. **Open source:** pipeline generalizes to future pose-enabled matches.
