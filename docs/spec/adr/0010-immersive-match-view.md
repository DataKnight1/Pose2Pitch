# ADR-0010 · Immersive full-match viewing

Accepted on 2026-12-12 for P9-13.

## Context

The guided Studio is episode-based. The Lab owns a windowed full-match replay,
and the Twin computes analytical snapshots. A pitch-level interface needs bounded
data loading, independent camera control, and the same analytical clock across views.

## Decision

Mount a lazy Match Arena in the existing static shell. Share the spec 30 pose
buffer, period-aware playback controller, vendored Three.js scene and existing
match, episode, options and Twin endpoints. Load short segments with their
original pose guard and bounded cache. Render poses at the display clock under
spec 30. A visual blend of consecutive tracking XY and ball XYZ is permitted
only between adjacent 100 ms samples in the same period with finite coordinates
at both ends. Retain the source frame, detection flags and timestamp for all
analysis, stepping and links. Mark the visual blend explicitly and return to the
source sample on pause. Never interpolate an analytical input.

Use an independent pitch map for selection and fallback. Headset presentation
is optional and starts only after a gesture and a successful capability check.
Player and chase cameras are directed at the ball for viewing, with a limited tilt
that keeps the horizon in view. Their movement is eased during playback and exact on pause. No bearing or
eye height is exported as a player observation. Existing facing-resolved Lab
POV retains its own semantics. Leaving the view stops playback and releases
scene resources.

## Consequences

The analyst can revisit an exact tracking sample through a URL. Keeping a
second copy of either match or generating a video would add distribution
and licensing problems. This implementation keeps reconstruction local,
preserves missingness and adds no source or dependency. Hardware-specific
comfort, controller and performance checks remain release items. Metadata and segment
requests have a 20 s limit, so a stalled connection ends in a retry.

## Evidence

See the [team pose alignment](../30_TEAM_POSE_PLAYBACK.md) and
[delivery record](../../../delivery/EXECUTION_RECORD.md).
