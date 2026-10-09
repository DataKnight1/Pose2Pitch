# Pose Analytics Specification

## Purpose

Transform SkillCorner's 29-joint 3D pose into stable, interpretable football features while respecting missingness and estimated error.

## 1. Required joint groups

### Orientation

- `lShoulder`, `rShoulder`
- `lHip`, `rHip`
- optional disambiguation: `nose`, `neck`, ears, movement direction

### Lower body

- hips, knees, ankles, heels, toes

### Trunk

- `neck`, `midHip`, shoulders, hips

## 2. Vector conventions

Pitch XY is global ground plane. Z is used for relative joint geometry only.

For points `a,b,c`, angle at `b`:

\[
\theta=\cos^{-1}\left(\frac{(a-b)\cdot(c-b)}{\|a-b\|\|c-b\|}\right)
\]

Clamp cosine numerically to `[-1,1]`.

## 3. Shoulder and hip axes

```text
shoulder_axis = rShoulder_xy - lShoulder_xy
hip_axis      = rHip_xy - lHip_xy
```

A body's forward direction is approximately perpendicular to the lateral axis, but this creates a 180° sign ambiguity.

## 4. Facing-direction disambiguation

Candidate forward vectors are `+perp(axis)` and `-perp(axis)`.

Resolve using a confidence-weighted hierarchy:

1. head/nose geometry when reliable;
2. recent movement direction when speed exceeds configurable threshold;
3. temporal continuity with previous high-confidence facing direction;
4. otherwise mark facing direction ambiguous rather than guessing.

Shoulder and hip estimates can be fused with weights based on joint uncertainty.

Never force a direction when evidence is insufficient.

## 5. Orientation confidence

A normalized confidence can combine:

- availability of shoulder pair;
- availability of hip pair;
- uncertainty of those joints;
- agreement between shoulder- and hip-derived axes;
- successful facing sign disambiguation;
- temporal stability.

This is a project-derived quality measure, not a SkillCorner probability. Label accordingly.

## 6. Relative orientation

For defender facing angle `φ` and target bearing `β`:

```text
delta = wrap_to_pi(β - φ)
absolute_alignment_error = abs(delta)
```

Targets:

- ball;
- own goal;
- selected/relevant attacker.

Expose both signed direction and absolute error where useful.

## 7. Knee flexion proxy

Use 3D hip-knee-ankle angle per side. This is a geometric joint angle proxy, not a clinical measure.

## 8. Hip angle proxy

Use shoulder/hip/knee or trunk/hip/knee definition only after naming it explicitly. Avoid an ambiguous generic `hip_angle` field without a definition ID.

Preferred fields:

```text
left_trunk_hip_knee_angle_deg
right_trunk_hip_knee_angle_deg
```

## 9. Stance width

Foot centre per side can be derived from ankle/heel/toe joints when reliable.

```text
stance_width_m = distance(left_foot_xy, right_foot_xy)
```

Normalize by a player-local body scale, e.g. robust leg length estimated from valid pose frames:

```text
stance_width_norm = stance_width_m / median_leg_length_m
```

Player-local normalization reduces size bias.

## 10. Trunk lean

Use vector `neck - midHip` and the local/global vertical as appropriate. Because SkillCorner notes that Z is accurate relative to the player centroid but not necessarily in absolute pitch coordinates, intra-body vector geometry is acceptable; do not use pose Z to claim exact player elevation from the pitch.

## 11. Foot orientation

Foot direction may be estimated from heel → toe vectors when the relevant joints pass quality gates. Treat as optional; foot keypoints are likely noisier and can be occluded.

## 12. Temporal smoothing

Do not smooth across:

- missing segments longer than policy;
- substitution/off-pitch boundaries;
- period boundaries;
- identity discontinuities.

Use smoothing only after raw features are retained. Persist `*_raw` during experiments when needed.

## 13. Pose quality defaults

These are configurable starting policies, not empirical truths:

- headline orientation requires both shoulders or both hips plus a sign-disambiguation signal;
- reject a component if critical joint uncertainty exceeds experiment-defined threshold;
- report coverage and uncertainty distribution before setting final thresholds.

Threshold values must be selected through `EXP-POSE-QUALITY`, not arbitrarily frozen here.

## 14. No medical inference

Allowed language:

- knee flexion angle;
- stance width;
- trunk lean;
- movement readiness proxy.

Disallowed without dedicated validated evidence:

- injury risk;
- ACL risk;
- biomechanical defect;
- diagnosis;
- unsafe technique.
