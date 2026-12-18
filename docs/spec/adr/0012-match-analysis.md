# ADR-0012 · Match analysis and measured running examples

Accepted on 2026-12-14. Supersedes the navigation portion of ADR-0011.

The match owns playback. Its initial camera descent completes automatically and skips
motion on request. Analysis follows the selected sample. Reports pause the match and
open over it. Existing detailed links remain usable.

An average across a whole game cannot describe a common running posture. Use the
joint mode selected by the owner, defined in [spec 28](../28_DEMO_PERFORMANCE_RISK_MODEL.md).
Compute on demand per player in the read-only store, using period-aware timestamps and
retrieving skeletons only for winning examples. Coverage and confidence travel with
the result. This adds a descriptive summary without changing any fitted model or experiment.
