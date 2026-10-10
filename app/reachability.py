"""Short-horizon reachability: XY baseline and pose-conditioned variants (P2-02/P2-04).

XY baseline (`reach_xy_v1`) — Fujimura & Sugihara (2005) motion model with linear
resistance, dv/dt = a_max * e - beta * v with beta = a_max / v_max and a freely chosen
unit control direction e. After a reaction delay tau (ballistic continuation of the
current velocity v0), the set reachable after s more seconds is a disk:

    centre(s) = p_tau + v0 * (1 - exp(-beta s)) / beta
    radius(s) = v_max * (s - (1 - exp(-beta s)) / beta)

Arrival time T(x) is the first t at which x lies in the disk. All units SI.

Pose-conditioned variants (EXPERIMENTAL research decompositions, not calibrated
biomechanics; `T_pose = T_turn + T_translation`, T_control not modelled):

* `additive_turn`: T = T_xy + max(0, phi - phi_free) / omega, where phi is the angle
  between the resolved torso facing and the initial direction to the target;
* `directional_capacity`: v_max and a_max scaled by
  g(phi) = 1 - (1 - g_back) * (phi / 180) ** k (slower when moving away from facing).

Both need a *resolved* facing (facing_v2); otherwise they return None with a reason
and never silently fall back to the XY model.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:  # NumPy is imported lazily by the vectorized functions below.
    import numpy as np
    from numpy.typing import ArrayLike

REACH_XY_VERSION = "reach_xy_v1"
REACH_POSE_VERSION = "reach_pose_v1"
MAX_TIME_S = 12.0
SCAN_STEP_S = 0.02


@dataclass(frozen=True)
class MotionParams:
    """Defaults are placeholders; experiments fit them on training folds only."""

    reaction_s: float = 0.2
    max_accel_mps2: float = 7.0
    max_speed_mps: float = 8.0

    @property
    def beta(self) -> float:
        """Drag coefficient (1/s): maximum acceleration divided by maximum speed."""
        return self.max_accel_mps2 / self.max_speed_mps

    def scaled(self, factor: float) -> "MotionParams":
        """Copy with acceleration and speed multiplied by `factor` (coverage calibration)."""
        return replace(self, max_accel_mps2=self.max_accel_mps2 * factor, max_speed_mps=self.max_speed_mps * factor)


@dataclass(frozen=True)
class PoseParams:
    """Uncalibrated defaults; identifiable only from full-match pose data."""

    free_angle_deg: float = 45.0
    turn_rate_deg_s: float = 500.0
    backward_capacity: float = 0.55
    capacity_exponent: float = 1.5


def _valid(*values: float) -> bool:
    """True when every value is a finite number."""
    return all(isinstance(v, (int, float)) and math.isfinite(v) for v in values)


def reachable_disk(
    p0: Sequence[float], v0: Sequence[float], horizon_s: float, params: MotionParams = MotionParams()
) -> tuple[tuple[float, float], float] | None:
    """(centre, radius) of the reachable set `horizon_s` seconds after t0."""
    if not _valid(*p0, *v0, horizon_s) or horizon_s < 0:
        return None
    tau = min(horizon_s, params.reaction_s)
    px, py = p0[0] + v0[0] * tau, p0[1] + v0[1] * tau
    s = horizon_s - tau
    beta = params.beta
    drift = (1.0 - math.exp(-beta * s)) / beta
    return (px + v0[0] * drift, py + v0[1] * drift), params.max_speed_mps * (s - drift)


def arrival_time_xy(
    p0: Sequence[float],
    v0: Sequence[float],
    target: Sequence[float],
    params: MotionParams = MotionParams(),
    max_time_s: float = MAX_TIME_S,
) -> float | None:
    """Minimum time (s) to reach `target`; None if inputs invalid; inf if beyond max_time_s."""
    if not _valid(*p0, *v0, *target):
        return None
    tau = params.reaction_s
    px, py = p0[0] + v0[0] * tau, p0[1] + v0[1] * tau
    beta, vmax = params.beta, params.max_speed_mps

    def gap(s: float) -> float:
        """Distance still to cover at time `s` after the reaction delay; its root is the arrival time."""
        drift = (1.0 - math.exp(-beta * s)) / beta
        cx, cy = px + v0[0] * drift, py + v0[1] * drift
        return math.hypot(target[0] - cx, target[1] - cy) - vmax * (s - drift)

    # Reachable during the reaction delay only if the ballistic path passes through it.
    if math.hypot(target[0] - p0[0], target[1] - p0[1]) < 1e-9:
        return 0.0
    if gap(0.0) <= 0.0:
        return tau
    s_prev, s = 0.0, SCAN_STEP_S
    while s <= max_time_s - tau:
        if gap(s) <= 0.0:
            lo, hi = s_prev, s
            for _ in range(40):
                mid = (lo + hi) / 2
                if gap(mid) <= 0.0:
                    hi = mid
                else:
                    lo = mid
            return tau + hi
        s_prev, s = s, s + SCAN_STEP_S
    return math.inf


def _bearing_deg(a: Sequence[float], b: Sequence[float]) -> float | None:
    """Direction in degrees from `a` to `b`, or `None` if the points coincide."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if math.hypot(dx, dy) < 1e-9:
        return None
    return math.degrees(math.atan2(dy, dx))


def facing_offset_deg(facing_deg: float, origin: Sequence[float], target: Sequence[float]) -> float | None:
    """Absolute angle in [0, 180] between the facing and the direction from `origin` to `target`."""
    bearing = _bearing_deg(origin, target)
    if bearing is None:
        return None
    return abs((bearing - facing_deg + 180.0) % 360.0 - 180.0)


def directional_factor(offset_deg: float, pose: PoseParams = PoseParams()) -> float:
    """Speed-capacity factor in [backward_capacity, 1] that falls with the facing offset (directional_capacity)."""
    return 1.0 - (1.0 - pose.backward_capacity) * (min(180.0, max(0.0, offset_deg)) / 180.0) ** pose.capacity_exponent


def arrival_time_pose(
    p0: Sequence[float],
    v0: Sequence[float],
    target: Sequence[float],
    facing_deg: float | None,
    variant: str = "additive_turn",
    params: MotionParams = MotionParams(),
    pose: PoseParams = PoseParams(),
) -> dict:
    """Pose-conditioned arrival time with its decomposition. Requires resolved facing."""
    base = {
        "variant": variant,
        "model_version": REACH_POSE_VERSION,
        "t_xy_s": None,
        "t_turn_s": None,
        "t_pose_s": None,
        "recovery_debt_s": None,
        "facing_offset_deg": None,
        "status": "unavailable",
    }
    t_xy = arrival_time_xy(p0, v0, target, params)
    base["t_xy_s"] = t_xy
    if facing_deg is None or not _valid(facing_deg):
        return {**base, "reason": "facing_unresolved"}
    if t_xy is None:
        return {**base, "reason": "invalid_state"}
    origin = (p0[0] + v0[0] * params.reaction_s, p0[1] + v0[1] * params.reaction_s)
    offset = facing_offset_deg(facing_deg, origin, target)
    if offset is None:
        return {
            **base,
            "status": "available",
            "t_turn_s": 0.0,
            "t_pose_s": t_xy,
            "recovery_debt_s": 0.0,
            "facing_offset_deg": 0.0,
        }
    if variant == "additive_turn":
        t_turn = max(0.0, offset - pose.free_angle_deg) / pose.turn_rate_deg_s
        t_pose = t_xy + t_turn
    elif variant == "directional_capacity":
        t_pose = arrival_time_xy(p0, v0, target, params.scaled(directional_factor(offset, pose)))
        t_turn = t_pose - t_xy if math.isfinite(t_pose) and math.isfinite(t_xy) else math.inf
    else:
        raise ValueError(f"unknown pose variant {variant!r}")
    return {
        **base,
        "status": "available",
        "t_turn_s": t_turn,
        "t_pose_s": t_pose,
        "recovery_debt_s": (t_pose - t_xy) if math.isfinite(t_pose) and math.isfinite(t_xy) else math.inf,
        "facing_offset_deg": round(offset, 3),
    }


def params_dict(params: MotionParams, pose: PoseParams | None = None) -> dict:
    """JSON-ready parameters and model versions of the XY (and optional pose) reachability model."""
    out = {"xy": asdict(params), "model_version": REACH_XY_VERSION}
    if pose is not None:
        out["pose"] = asdict(pose)
        out["pose_model_version"] = REACH_POSE_VERSION
    return out


def reachable_disks(
    x: ArrayLike,
    y: ArrayLike,
    vx: ArrayLike,
    vy: ArrayLike,
    horizon_s: ArrayLike,
    params: MotionParams = MotionParams(),
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized `reachable_disk` for arrays (NumPy). Returns (cx, cy, radius)."""
    import numpy as np

    x, y, vx, vy, h = (np.asarray(a, dtype=float) for a in (x, y, vx, vy, horizon_s))
    tau = np.minimum(h, params.reaction_s)
    s = h - tau
    drift = (1.0 - np.exp(-params.beta * s)) / params.beta
    cx = x + vx * tau + vx * drift
    cy = y + vy * tau + vy * drift
    return cx, cy, params.max_speed_mps * (s - drift)


def arrival_time_xy_pairs(
    x: ArrayLike,
    y: ArrayLike,
    vx: ArrayLike,
    vy: ArrayLike,
    tx: ArrayLike,
    ty: ArrayLike,
    params: MotionParams = MotionParams(),
    max_time_s: float = MAX_TIME_S,
    step_s: float = SCAN_STEP_S,
) -> np.ndarray:
    """Vectorized `arrival_time_xy` for paired arrays (one target per player state).

    Same scan-then-bisect semantics as the scalar version: the first scan step at which
    the target is inside the reachable disk brackets the crossing, then one vectorized
    bisection refines all brackets together.
    """
    import numpy as np

    x, y, vx, vy, tx, ty = (np.asarray(a, dtype=float) for a in (x, y, vx, vy, tx, ty))
    tau, beta, vmax = params.reaction_s, params.beta, params.max_speed_mps
    px, py = x + vx * tau, y + vy * tau

    def gap(s: float | np.ndarray, idx: slice | np.ndarray = slice(None)) -> np.ndarray:
        """Vectorized remaining distance at time `s` for the selected pairs; its root is the arrival time."""
        drift = (1.0 - np.exp(-beta * s)) / beta
        return np.hypot(tx[idx] - (px[idx] + vx[idx] * drift), ty[idx] - (py[idx] + vy[idx] * drift)) - vmax * (
            s - drift
        )

    n = len(x)
    out = np.full(n, np.inf)
    same = np.hypot(tx - x, ty - y) < 1e-9
    out[same] = 0.0
    pending = ~same
    at_tau = pending & (gap(0.0) <= 0)
    out[at_tau] = tau
    pending &= ~at_tau
    lo = np.full(n, np.nan)
    hi = np.full(n, np.nan)
    s_prev, s = 0.0, step_s
    while pending.any() and s <= max_time_s - tau:
        idx = np.flatnonzero(pending)
        hit = gap(s, idx) <= 0
        if hit.any():
            lo[idx[hit]], hi[idx[hit]] = s_prev, s
            pending[idx[hit]] = False
        s_prev, s = s, s + step_s
    bracketed = np.flatnonzero(np.isfinite(hi))
    if len(bracketed):
        a, b = lo[bracketed], hi[bracketed]
        for _ in range(40):
            mid = (a + b) / 2
            inside = gap(mid, bracketed) <= 0
            b = np.where(inside, mid, b)
            a = np.where(inside, a, mid)
        out[bracketed] = tau + b
    return out


def turn_penalty_s(
    facing_deg: ArrayLike,
    origin_x: ArrayLike,
    origin_y: ArrayLike,
    tx: ArrayLike,
    ty: ArrayLike,
    pose: PoseParams = PoseParams(),
) -> np.ndarray:
    """Vectorized additive_turn penalty; NaN where facing is unavailable."""
    import numpy as np

    facing = np.asarray(facing_deg, dtype=float)
    bearing = np.degrees(np.arctan2(np.asarray(ty) - origin_y, np.asarray(tx) - origin_x))
    offset = np.abs((bearing - facing + 180.0) % 360.0 - 180.0)
    return np.maximum(0.0, offset - pose.free_angle_deg) / pose.turn_rate_deg_s


def pose_reach_boundaries(
    states: Sequence[tuple[float, float, float, float, float]],
    horizon_s: float,
    params: MotionParams = MotionParams(),
    pose: PoseParams = PoseParams(),
    directions: int = 36,
    n_radii: int = 80,
) -> list[list[list[float]]]:
    """Outer boundary of {x: T_xy(x) + T_turn(x) <= h} (additive_turn) for many states at once.

    `states`: `(x, y, vx, vy, facing_deg)` with a *resolved* facing. Each boundary is sampled
    along `directions` rays from the XY disk centre (the same rays the XY disk is drawn
    with), so the two regions can be compared ray by ray. One vectorized call for all
    states; identical semantics to evaluating each state separately.
    """
    import numpy as np

    if not states:
        return []
    angles = np.linspace(0, 2 * math.pi, directions, endpoint=False)
    blocks, meta = [], []
    for x, y, vx, vy, facing in states:
        (cx, cy), radius = reachable_disk((x, y), (vx, vy), horizon_s, params)
        radii = np.linspace(0.0, max(radius, 0.0) + 0.5, n_radii)
        tx = (cx + np.outer(np.cos(angles), radii)).ravel()
        ty = (cy + np.outer(np.sin(angles), radii)).ravel()
        blocks.append((x, y, vx, vy, facing, tx, ty))
        meta.append((cx, cy, radii))
    n = directions * n_radii
    col = lambda i: np.repeat([b[i] for b in blocks], n)  # noqa: E731
    x, y, vx, vy, facing = (col(i) for i in range(5))
    tx = np.concatenate([b[5] for b in blocks])
    ty = np.concatenate([b[6] for b in blocks])
    t = arrival_time_xy_pairs(x, y, vx, vy, tx, ty, params, max_time_s=horizon_s + 0.5)
    t = t + turn_penalty_s(facing, x + vx * params.reaction_s, y + vy * params.reaction_s, tx, ty, pose)
    inside = (t <= horizon_s).reshape(len(blocks), directions, n_radii)
    out = []
    for k, (cx, cy, radii) in enumerate(meta):
        boundary = []
        for j, a in enumerate(angles):
            hits = np.flatnonzero(inside[k, j])
            r = radii[hits.max()] if len(hits) else 0.0
            boundary.append([round(cx + r * math.cos(a), 3), round(cy + r * math.sin(a), 3)])
        out.append(boundary)
    return out
