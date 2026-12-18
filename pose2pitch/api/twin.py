"""Defensive Twin snapshot, episode and research API."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Query

from pose2pitch.data.db import connect, database_path
from pose2pitch.twin.defensive_twin import anatomy_episodes, match_observation, twin_episodes
from pose2pitch.data.services import require_configured_match
from pose2pitch.twin.twin_research import SPATIAL_EXPERIMENT_ID, recorded_research

router = APIRouter(prefix="/api")


@lru_cache(maxsize=24)
def _snapshot(
    store: str,
    modified_ns: int,
    match_id: int,
    period: int,
    timestamp_ms: int,
    horizon_ms: int,
    player_id: int | None,
    target_player_id: int | None,
    cell_m: float,
) -> dict[str, Any]:
    # Store identity and modification time invalidate this small, process-local cache after rebuilds.
    """Compute or retrieve the bounded snapshot for this version of the processed store."""
    from pose2pitch.twin.twin_models import analyze_snapshot

    with connect() as con:
        frame, latest, history = match_observation(
            con, match_id, period, timestamp_ms, horizon_ms, player_id, target_player_id
        )
    return analyze_snapshot(frame, latest, history, cell_m) if frame["status"] == "available" else frame


@router.get("/matches/{match_id}/defensive-twin", response_model=None)
def defensive_twin(
    match_id: int,
    period: int,
    timestamp_ms: int,
    horizon_ms: int = 1000,
    player_id: int | None = None,
    target_player_id: int | None = None,
    cell_m: float = Query(3.0, ge=2.0, le=8.0),
) -> dict[str, Any]:
    """Bound the analysis to one recorded tracking sample and pitch grid."""
    require_configured_match(match_id)
    if not 2.0 <= cell_m <= 8.0:
        raise ValueError("cell_m must be between 2 and 8")
    path = database_path()
    return _snapshot(
        str(path),
        path.stat().st_mtime_ns if path.exists() else 0,
        match_id,
        period,
        timestamp_ms,
        horizon_ms,
        player_id,
        target_player_id,
        cell_m,
    )


@lru_cache(maxsize=4)
def _anatomy_episodes(store: str, modified_ns: int, match_id: int) -> dict[str, Any]:
    """Cache pose eligibility for the current processed store."""
    with connect() as con:
        return anatomy_episodes(con, match_id)


@router.get("/matches/{match_id}/defensive-twin/episodes", response_model=None)
def defensive_twin_episodes(match_id: int, event_type: str | None = None, anatomy: bool = False) -> dict[str, Any]:
    """Return recorded on-ball and off-ball interactions on the match clock."""
    require_configured_match(match_id)
    if anatomy:
        path = database_path()
        return _anatomy_episodes(str(path), path.stat().st_mtime_ns if path.exists() else 0, match_id)
    with connect() as con:
        return twin_episodes(con, match_id, event_type)


@router.get("/defensive-twin/research", response_model=None)
def defensive_twin_research() -> dict[str, Any]:
    """Read the recorded full-data results and their reproducibility commit."""
    return {**recorded_research(), "spatial_evaluation": recorded_research(SPATIAL_EXPERIMENT_ID)}
