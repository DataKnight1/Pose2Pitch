# Three.js r169

Pinned to Three.js 0.169.0, matching the local soccerviewer reference.

- `three.module.min.js`: https://raw.githubusercontent.com/mrdoob/three.js/r169/build/three.module.min.js
- `OrbitControls.js`: https://raw.githubusercontent.com/mrdoob/three.js/r169/examples/jsm/controls/OrbitControls.js
- `LICENSE.three`: https://raw.githubusercontent.com/mrdoob/three.js/r169/LICENSE

OrbitControls has one local modification: its bare `three` import uses
`./three.module.min.js` so native browser modules work without a build tool,
import map, package manager, or network access at runtime.

The reference viewer's lighting and camera approach informed the pose viewer.
No reference match data, animation clips, or player model assets are used.
# Lucide

`lucide.min.js` is the unmodified UMD build of lucide 0.468.0 from
`https://unpkg.com/lucide@0.468.0/dist/umd/lucide.min.js`.
The ISC license is included as `LICENSE.lucide`. Used only for local UI icons.
