"""Narrow, read-only source access for the locally bundled SkillCorner readers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .config import ROOT, SETTINGS

# JSON routes return plain documents whose schemas are specified in docs/spec/;
# `response_model=None` keeps their return annotations without adding Pydantic validation.
router = APIRouter()
RAW_ROOT = ROOT / "data" / "raw"
SOURCE_FILES = {
    "metadata": ("_match.json", "application/json"),
    "tracking": ("_tracking_extrapolated.jsonl", "application/x-ndjson"),
    "events": ("_dynamic_events.csv", "text/csv"),
    "phases": ("_phases_of_play.csv", "text/csv"),
}


def source_path(match_id: int, kind: str) -> Path:
    """Resolved path of a raw source file for the bundled readers, confined to `data/raw/<match_id>/`.

    Raises:
        HTTPException: 404 for an unconfigured match or kind, or a path outside the raw directory.
    """
    if match_id not in SETTINGS["matches"] or kind not in SOURCE_FILES:
        raise HTTPException(404, "Reader source not configured")
    root = RAW_ROOT.resolve()
    directory = (root / str(match_id)).resolve()
    path = (directory / f"{match_id}{SOURCE_FILES[kind][0]}").resolve()
    if directory.parent != root or path.parent != directory:
        raise HTTPException(404, "Reader source unavailable")
    return path


@router.get("/api/matches/{match_id}/reader-files", response_model=None)
def reader_files(match_id: int) -> dict[str, Any]:
    """List the raw files the native readers can load for a match, with availability and size."""
    files = []
    for kind in SOURCE_FILES:
        path = source_path(match_id, kind)
        available = path.is_file()
        files.append(
            {
                "kind": kind,
                "name": path.name,
                "url": f"/api/matches/{match_id}/reader-files/{kind}",
                "bytes": path.stat().st_size if available else None,
                "available": available,
            }
        )
    return {"match_id": match_id, "lineage": "SOURCE", "files": files}


@router.get("/api/matches/{match_id}/reader-files/{kind}")
def reader_file(match_id: int, kind: str) -> FileResponse:
    """Stream one raw source file (match JSON, tracking, events or phases) to the native readers."""
    path = source_path(match_id, kind)
    if not path.is_file():
        raise HTTPException(404, f"{kind.capitalize()} source file is not available locally")
    return FileResponse(path, media_type=SOURCE_FILES[kind][1], filename=path.name)
