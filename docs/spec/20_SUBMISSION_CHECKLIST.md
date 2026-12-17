# Analytics Cup Submission Checklist

## Competition compliance

- [ ] Region selected and eligibility confirmed.
- [ ] Only allowed SkillCorner/prior Cup football data used.
- [ ] No external broadcast video.
- [ ] No external tracking/event/scouting labels.
- [ ] Player faces and club logos omitted unless organisers explicitly approve.
- [ ] All tools/dependencies required to reproduce are open-source.

## Repository

- [ ] Public GitHub repository.
- [ ] `LICENSE.md` exists.
- [ ] No raw competition data committed.
- [ ] No secrets/credentials.
- [ ] Clean file structure.
- [ ] Lockfiles committed.
- [ ] `AGENTS.md` and methodology docs current.
- [ ] Releases/tags identify final submission version.

## Reproducibility

- [ ] Fresh clone tested.
- [ ] Official data acquisition documented.
- [ ] Hash/manifest verification works.
- [ ] Both pose matches process successfully.
- [ ] Headline experiment reruns from documented command.
- [ ] Dashboard launches from clean environment.

## Methodology

- [ ] Pose coverage and missingness reported.
- [ ] Uncertainty handled explicitly.
- [ ] Tracking-only benchmark included.
- [ ] Pose-aware method compared fairly.
- [ ] Split prevents obvious temporal leakage.
- [ ] DRS version/weights documented.
- [ ] Case-study selection rule documented.
- [ ] Two-match generalisation limitation explicit.
- [ ] No medical claims. Body-load flags carry their "does not predict an injury" statement.

## Dashboard

- [ ] Selected player information comes from SkillCorner metadata.
- [ ] Kit colours come from SkillCorner metadata.
- [ ] Synthetic reconstruction clearly labelled.
- [ ] Missing pose is visible, not fabricated.
- [ ] Metric confidence/quality visible.
- [ ] Event fields show null when not applicable.
- [ ] `DRS-core` and context-enriched variants distinguished.

## Competition README

- [ ] <=1000 words.
- [ ] <=2 figures/tables total.
- [ ] Clear sporting question.
- [ ] Method summarized.
- [ ] Main result stated without overclaiming.
- [ ] Reproduction commands included.
- [ ] Data source credited.
- [ ] Limitations included.
- [ ] Detailed docs linked.

## One-minute pitch

- [ ] <=60 seconds.
- [ ] Presenter/teammate voice/presentation compliant.
- [ ] Problem in first 10 seconds.
- [ ] Pose novelty shown visually.
- [ ] One result, not ten.
- [ ] Digital twin shown as interface to the method.
- [ ] Open-source value mentioned.

## Final safety audit

```bash
# examples — implement repository scripts
make verify-no-data
make test
make build
make reproduce-headline
```

- [ ] Search Git history for large/raw files.
- [ ] Search repository for tokens/secrets.
- [ ] Dependency licence review complete.
- [ ] Competition rules checked once more on submission day.
