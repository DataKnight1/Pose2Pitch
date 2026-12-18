"""Layers of the live match page: expected threat, pitch control, body load and running statistics."""

from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Callable

import duckdb
from fastapi import APIRouter, Query

from pose2pitch.api.analytics import BALL, MOTION
from pose2pitch.body.body_load import match_body_load
from pose2pitch.config import ROOT, SETTINGS
from pose2pitch.data.db import connect, database_path
from pose2pitch.match.duel_clusters import match_duel_clusters
from pose2pitch.match.live_match import match_ledger
from pose2pitch.research.model_register import model_register
from pose2pitch.match.pass_threat import match_passes
from pose2pitch.data.services import require_configured_match
from pose2pitch.space.threat import control_window, threat_document

# JSON routes return plain documents specified in docs/api.md.
router = APIRouter(prefix="/api")
Document = dict[str, object]
MATCH_DOCUMENTS: dict[str, Callable[[duckdb.DuckDBPyConnection, int], Document]] = {
    "body-load": match_body_load,
    "live": match_ledger,
    "passes": match_passes,
    "duel-clusters": match_duel_clusters,
}
# Whole-match documents are kept on disk (gitignored, disposable), so a restart reuses them.
CACHE_DIR: Path = ROOT / "data" / "cache" / "layers"


@lru_cache(maxsize=1)
def code_fingerprint() -> str:
    """Hash of every application module and the settings, fixed for the life of this process.

    Any code or settings change gives new cache files, so a document computed by older
    code is never served.
    """
    digest = hashlib.sha256()
    for module in sorted((ROOT / "pose2pitch").rglob("*.py")):
        digest.update(module.relative_to(ROOT).as_posix().encode())
        digest.update(module.read_bytes())
    digest.update(json.dumps(SETTINGS, sort_keys=True, default=str).encode())
    return digest.hexdigest()[:16]


def cache_path(store: tuple[str, int], name: str) -> Path:
    """Cache file of one whole-match document for this store version and code."""
    key: str = hashlib.sha256(f"{store[0]}:{store[1]}".encode()).hexdigest()[:12]
    return CACHE_DIR / f"{name}_{key}_{code_fingerprint()}.json"


def cached_document(store: tuple[str, int], name: str, build: Callable[[], Document]) -> Document:
    """The document from its cache file, or built and then written atomically (write failures ignored)."""
    target: Path = cache_path(store, name)
    try:
        cached: object = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(cached, dict):
            return cached
    except (OSError, ValueError):
        pass
    document: Document = build()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp: Path = target.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(document, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, target)
    except (OSError, TypeError, ValueError):
        pass
    return document


def _store_version() -> tuple[str, int]:
    """Identity of the processed store, so cached documents never outlive a rebuild."""
    path = database_path()
    return str(path), path.stat().st_mtime_ns if path.exists() else 0


@lru_cache(maxsize=2)
def _threat(store: tuple[str, int]) -> Document:
    """Threat surface of this store version."""

    def build() -> Document:
        """Compute the surface from the store."""
        with connect() as con:
            return threat_document(con)

    return cached_document(store, "threat-surface", build)


@lru_cache(maxsize=8)
def _match_document(store: tuple[str, int], name: str, match_id: int) -> Document:
    """Whole-match document of this store version."""

    def build() -> Document:
        """Compute the document from the store."""
        with connect() as con:
            return MATCH_DOCUMENTS[name](con, match_id)

    return cached_document(store, f"{name}-{match_id}", build)


@lru_cache(maxsize=64)
def _control(store: tuple[str, int], match_id: int, start_clock_ms: int, duration_ms: int, step_ms: int) -> Document:
    """One pitch-control window of this store version."""
    with connect() as con:
        return control_window(con, match_id, start_clock_ms, duration_ms, step_ms, MOTION, BALL)


def warm_layers() -> None:
    """Compute the whole-match documents of every configured match before the first visitor needs them."""
    store: tuple[str, int] = _store_version()
    _threat(store)
    for match_id in SETTINGS["matches"]:
        for name in MATCH_DOCUMENTS:
            _match_document(store, name, match_id)


@router.get("/threat-surface", response_model=None)
def threat_surface_endpoint() -> Document:
    """Smoothed SkillCorner xthreat per pitch cell for a left-to-right attack (threat_surface_v1)."""
    return _threat(_store_version())


@router.get("/matches/{match_id}/pitch-control", response_model=None)
def pitch_control(
    match_id: int,
    start_clock_ms: int = Query(..., ge=0),
    duration_ms: int = Query(8000, ge=400, le=20000),
    step_ms: int = Query(400, ge=200, le=2000, multiple_of=100),
) -> Document:
    """Who controls each cell first, per sample of a playback window (pitch_control_v1, EXPERIMENTAL)."""
    require_configured_match(match_id)
    return _control(_store_version(), match_id, start_clock_ms, duration_ms, step_ms)


@router.get("/matches/{match_id}/body-load", response_model=None)
def body_load(match_id: int) -> Document:
    """Potential-risk actions and the limb that carries them (body_load_v1, EXPERIMENTAL, non-medical)."""
    require_configured_match(match_id)
    return _match_document(_store_version(), "body-load", match_id)


@router.get("/matches/{match_id}/live", response_model=None)
def live_match(match_id: int) -> Document:
    """Events and running totals that the live drawer folds up to the playhead (live_match_v1)."""
    require_configured_match(match_id)
    return _match_document(_store_version(), "live", match_id)


@router.get("/matches/{match_id}/passes", response_model=None)
def passes(match_id: int) -> Document:
    """Every pass with SkillCorner's threat value, for the animated pass arcs (pass_threat_v2, SOURCE)."""
    require_configured_match(match_id)
    return _match_document(_store_version(), "passes", match_id)


@router.get("/models", response_model=None)
def models() -> Document:
    """Each model of the match page with its evidence level and the recorded numbers (model_register_v1)."""
    return model_register()


@router.get("/matches/{match_id}/duel-clusters", response_model=None)
def duel_clusters(match_id: int) -> Document:
    """Groups of similar duels and each duel's closest neighbours (duel_clusters_v1, DERIVED, descriptive)."""
    require_configured_match(match_id)
    return _match_document(_store_version(), "duel-clusters", match_id)
