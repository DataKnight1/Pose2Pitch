# UI Data Lineage Matrix

Every dashboard field must map to an allowed source or a documented derived metric. This matrix is normative for UI implementation.

| UI element | Value | Source / derivation | Allowed state |
|---|---|---|---|
| Fixture | team names | `{match_id}_match.json` | observed |
| Score | home/away score | `{match_id}_match.json` | observed |
| Team colour | jersey colour | `{match_id}_match.json` | observed |
| Player name/number/role | lineup/player fields | `{match_id}_match.json` | observed |
| Match clock | timestamp/period | tracking/pose canonical clock | observed/normalized |
| Player XY | x/y | tracking | observed or source-extrapolated/interpolated, flagged |
| Ball XYZ/XY | ball data | tracking/pose frame source | observed where present |
| Skeleton | 29 joints | Body Pose | observed only unless explicitly marked experimental imputation |
| Joint uncertainty | `p90_mae_cm` | Body Pose | observed |
| Current possession | possession group/player | tracking | observed |
| Current event | event row | dynamic events | observed |
| Phase of play | phase row/window | phases of play | observed |
| Pressure | pressure columns | dynamic events | observed where applicable |
| EPV delta | EPV columns | dynamic events | observed where applicable |
| Time to impact | dynamic-event column | dynamic events | observed where applicable |
| Passing-option ease | dynamic-event column | dynamic events | observed where applicable |
| Speed | XY derivative after documented smoothing | derived |
| Acceleration | velocity derivative | derived |
| Distance to ball | Euclidean pitch distance | derived |
| Distance to attacker | Euclidean pitch distance | derived |
| Distance to own goal | pitch geometry | derived |
| Body-facing angle | shoulders/hips + sign resolver | derived pose metric |
| Angle to ball | circular difference facing vs ball bearing | derived |
| Angle to goal | circular difference facing vs goal bearing | derived |
| Knee angles | hip-knee-ankle 3D angle | derived pose metric |
| Stance width | foot-centre distance | derived pose metric |
| Pose quality | required joints + uncertainty rules | project-derived quality |
| DRS-core | versioned component score | derived heuristic/metric |
| DRS-context | versioned score with context | derived heuristic/metric |
| Pitch control | project model if implemented | modelled; must show methodology |
| Defender POV | selected XY + facing vector | reconstructed visual perspective |

## Tooltip contract

Each analytical widget tooltip can expose:

```text
Display name
Definition ID
Value + unit
Source class: observed / interpolated / derived / modelled
Metric version
Quality/confidence
Timestamp
```

## Forbidden UI values

Do not display unless the allowed dataset contains or the project derives them from allowed inputs:

- age from web search;
- nationality from web search;
- transfer value;
- GPS/physical values from another provider;
- xG or event values from another event provider;
- broadcast camera frame/image.

## Synthetic visuals

Pitch textures, neutral player meshes, skeleton primitives and generic UI icons are implementation assets, not football observations. Keep them generic and licence-safe. They must not encode external match facts.

## Local presentation assets

User-provided `Players/<club>/` photos and `Club Logos/` badges are UI-only.
They never enter feature generation, analytics tables, models or research outputs.
The source roster remains `{match_id}_match.json`; first/last names and player IDs
are never inferred from images. The UI displays the whitespace-normalized source
full name, retaining the source short name as a fallback.

`scripts/prepare_assets.py` matches filenames within the explicit team mapping in
`config/visual_assets.json`. Matching uses normalized full/short names or explicit
ID aliases, never fuzzy guessing. Accents, punctuation and whitespace can be
normalized for matching; source spelling is retained for canonical filenames.
Matched input photos are renamed to `<SkillCorner full name>.<original extension>`
without overwriting another file. Unmatched and ambiguous inputs remain untouched.
Generated photos are `web/assets/teams/<team_id>/players/<player_id>.webp`; badges
are `web/assets/teams/<team_id>/logo.svg`. A presentation-only manifest records IDs,
source names, paths and missing/unmatched inputs. Missing portraits use the
user-supplied `Players/No Photo.png`, copied to `web/assets/common/no-photo.png`.
If that optional image is unavailable, the built-in silhouette is the final
fallback. Raw competition data is never edited.
