# Competition Rules → Engineering Policy

This document converts the supplied Analytics Cup 2.0 rules into repository-level decisions. If the organisers publish a clarification, update this file and create an ADR.

## Allowed analytical data

The supplied rules state that the project must use only the SkillCorner dataset provided for the event and/or prior Analytics Cups. Additional video or additional SkillCorner tracking/event data obtained outside the competition can cause disqualification.

**Engineering policy:**

- Allowed: SkillCorner competition match metadata, tracking, dynamic events, phases of play, body pose and supplied aggregate data.
- Allowed: derived features calculated solely from allowed data.
- Allowed: open-source libraries and general-purpose methodological code.
- Not allowed in the competition deliverable: external match video, scraped tracking/event data, player photo datasets, external scouting labels.
- Decorative external sports assets are treated as **unsafe by default**. Use team names, numbers and kit colours already present in supplied metadata; use neutral vector/synthetic avatars. Ask organisers before adding club marks/logos.

## Reproducibility

Rules require execution without proprietary software.

**Policy:**

- No Excel, Tableau or Power BI dependency.
- Open-source languages and databases only (as built: Python, JavaScript, DuckDB).
- Exact dependency versions committed (`requirements*.txt`, every line pinned).
- Public repository must work from clean setup instructions.
- Data itself is not committed; scripts retrieve/verify official data or instruct the user where to place it.

## Open-source submission

Rules require a public GitHub repository with all relevant code/resources except data and an open-source licence. Submitted work remains open-source.

**Policy:**

- MIT licence by default unless changed deliberately.
- No source-available/non-commercial clauses.
- No dependency whose licence prevents redistribution of the project.
- `LICENSE.md`, `README.md`, reproducibility instructions and tests are release blockers.

## Submission artefacts

The competition snapshot supplied by the participant requires:

- a YouTube pitch of at most one minute;
- a public GitHub repository;
- a `README.md` of at most 1000 words;
- at most two figures/tables in that competition README;
- sufficient instructions to reproduce results in a clean environment.

The internal documentation can be much richer than the submission README. Before submission, create a concise competition-facing README from these specs.

## Timeline

The supplied competition snapshot lists:

- Challenge opens: 9 September 2026
- Submission deadline: 18 December 2026
- Finalists announced: 8 January 2027
- Europe final: 17 February 2027, Paris
- USA final: 24 February 2027, Boston

Do not hard-code a regional final into the product unless the participant has selected a region.

## Judging criteria

Treat each as 20%:

- relevance;
- methodology;
- originality;
- communication;
- open-source potential.

### Product implication

Every feature should support at least one of these criteria. A feature that only adds visual polish but increases methodological or reproducibility risk should be rejected.

## Competition compliance gate

Before every release candidate, answer **yes** to all:

- [ ] All football observations come from permitted SkillCorner data.
- [ ] No external video or player-image asset is required.
- [ ] Repository is public-ready and contains no raw data.
- [ ] Every dependency is open-source.
- [ ] Clean-environment reproduction succeeds.
- [ ] README limits can be met.
- [ ] Licence file is present.
- [ ] Claims accurately reflect the two-game pose sample and its limitations.
