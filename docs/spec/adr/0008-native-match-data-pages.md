# ADR-0008: Serve match data inside Pose2Pitch

- Status: Accepted
- Date: 2026-11-20

## Context

The copied SkillCorner readers depended on separate HTML apps, iframes and raw-file
downloads. They maintained a separate match clock and could lose the moment that
the analyst originally selected in Match Studio.

## Decision

Research Lab serves Tracking and Events as pages of the existing Pose2Pitch shell.
Tracking uses the processed segment API and Events uses a paginated index over
`dynamic_events`. Both use the playback clock from ADR-0004. The reader hash is an
alias for Tracking. The iframe assets, controller and raw-file delivery routes are
retired. The pipeline still acquires and processes the same competition inputs.

## Consequences

Each page can open from Studio and from the other page at a concrete period and
time. The UI handles single windows or pages, and the browser no longer downloads
whole tracking or event files for inspection. The original reader code is available
in repository history. Model, experiment and persistent store versions are unchanged.
