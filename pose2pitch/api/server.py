"""FastAPI application: static frontend, core `/api` routes and the stable error model (docs/api.md).

Run with `python -m pose2pitch [--host H] [--port P] [--open]`.
"""

from __future__ import annotations

import argparse
import gzip
import os
import re
import threading
import time
import webbrowser
from dataclasses import asdict, dataclass
from typing import Any, Literal

import orjson
import uvicorn
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from pose2pitch.config import ROOT, SETTINGS
from pose2pitch.data.db import database_path
from pose2pitch.api.analytics import router as analytics_router
from pose2pitch.api.live import router as live_router, warm_layers
from pose2pitch.api.twin import router as twin_router
from pose2pitch.research.published import restore_published_records
from pose2pitch.data.services import (
    event_context,
    list_matches,
    match_events,
    match_meta,
    performance_review,
    player_running_posture,
    player_snapshot,
    player_timeline,
    require_configured_match,
    tracking_segment,
)


@dataclass
class ApiError:
    """Details shared by runtime errors and their OpenAPI representation."""

    code: str
    message: str
    details: dict[str, Any]


@dataclass
class ErrorEnvelope:
    """Readable feedback for the frontend and structured details for API clients."""

    detail: str
    error: ApiError


INPUT_ERRORS = {422: {"model": ErrorEnvelope, "description": "Invalid request parameters"}}

# JSON routes return plain documents whose schemas are specified in docs/spec/;
# `response_model=None` keeps their return annotations without adding Pydantic validation.
app = FastAPI(
    title="Pose2Pitch API",
    version="0.3.0",
    description="Pose2Pitch product API over the Defensive Twin research engine.",
)
WEB = ROOT / "web"
REVALIDATE = {"Cache-Control": "no-cache"}
SEGMENT_GZIP_MIN_BYTES = 4096


class RevalidatedStaticFiles(StaticFiles):
    """Static files that the browser must revalidate before each reuse (`Cache-Control: no-cache`).

    The frontend is native ES modules with no build step and no hashed file names. Without this
    header a browser may reuse a cached module on heuristic freshness after an update and mix old and
    new modules ("does not provide an export named ..."). Unchanged files still answer 304 from their
    ETag, so revalidation stays cheap.
    """

    def file_response(
        self, full_path: os.PathLike, stat_result: os.stat_result, scope: Scope, status_code: int = 200
    ) -> Response:
        """The parent's file or 304 response, with the revalidation header added."""
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers.update(REVALIDATE)
        return response


app.mount("/css", RevalidatedStaticFiles(directory=str(WEB / "css")), name="css")
app.mount("/js", RevalidatedStaticFiles(directory=str(WEB / "js")), name="js")
app.mount("/assets", RevalidatedStaticFiles(directory=str(WEB / "assets")), name="assets")
app.mount("/film", RevalidatedStaticFiles(directory=str(WEB / "film"), html=True), name="film")
app.include_router(analytics_router, responses=INPUT_ERRORS)
app.include_router(twin_router, responses=INPUT_ERRORS)
app.include_router(live_router, responses=INPUT_ERRORS)

Timebase = Literal["match", "playback"]


def error_response(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    """Stable error model (23_API_CONTRACT.md); `detail` kept for existing clients."""
    envelope = ErrorEnvelope(message, ApiError(code, message, details or {}))
    return JSONResponse(status_code=status, content=asdict(envelope))


@app.exception_handler(FileNotFoundError)
async def _missing_store(_request: Request, _exc: FileNotFoundError) -> JSONResponse:
    """Keep local paths out of the missing-store response."""
    return error_response(
        503, "MATCH_NOT_PROCESSED", "Processed match data is unavailable. Run the data pipeline first."
    )


@app.exception_handler(RequestValidationError)
async def _invalid_parameter(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """Report rejected query and path parameters without echoing their raw inputs."""
    errors = exc.errors()
    fields = [str(error["loc"][-1]) for error in errors]
    temporal = fields[0].endswith("_ms") or fields[0] in ("period", "timebase")
    code = "INVALID_TIME_WINDOW" if temporal else "INVALID_PARAMETER"
    message = f"Invalid {fields[0]}. {errors[0]['msg']}"
    return error_response(422, code, message, {"fields": fields})


@app.exception_handler(KeyError)
async def _unknown_entity(_request: Request, exc: KeyError) -> JSONResponse:
    """Map an unknown episode, player or match to 404 with a specific error code."""
    message = exc.args[0] if exc.args else "Not found"
    text = str(message).lower()
    code = (
        "EPISODE_NOT_FOUND" if "episode" in text else "PLAYER_NOT_FOUND" if "player" in text else "MATCH_NOT_PROCESSED"
    )
    return error_response(404, code, str(message))


@app.exception_handler(ValueError)
async def _invalid_request(_request: Request, exc: ValueError) -> JSONResponse:
    """Map an invalid time window to 422 `INVALID_TIME_WINDOW`."""
    return error_response(422, "INVALID_TIME_WINDOW", str(exc))


@app.get("/")
def index() -> FileResponse:
    """Serve the single-page frontend (`web/index.html`), revalidated like the static files."""
    return FileResponse(str(WEB / "index.html"), headers=REVALIDATE)


@app.get("/api/health", response_model=None)
def health() -> dict[str, Any]:
    """Liveness and whether the processed store exists (path shown relative to the repository)."""
    path = database_path()
    try:
        shown = path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        shown = path.name
    return {
        "status": "ok",
        "database_exists": path.exists(),
        "database": shown,
        "project": SETTINGS["project_name"],
    }


@app.get("/api/matches", response_model=None)
def api_matches() -> list[dict[str, Any]]:
    """List the configured matches with their processing status."""
    return list_matches()


@app.get("/api/matches/{match_id}/meta", response_model=None, responses=INPUT_ERRORS)
def api_meta(match_id: int) -> dict[str, Any]:
    """Match metadata: teams, players, periods, playback clock and pose source."""
    return match_meta(match_id)


def _accepts_gzip(request: Request) -> bool:
    """Require an explicit gzip offer and respect a zero quality value."""
    for header in request.headers.getlist("accept-encoding"):
        for token in header.split(","):
            offer = re.fullmatch(r"gzip(?:\s*;\s*q\s*=\s*(0(?:\.\d{0,3})?|1(?:\.0{0,3})?))?", token.strip(), re.I)
            if offer:
                return float(offer[1] or "1") > 0
    return False


@app.get("/api/matches/{match_id}/segment", response_model=None, responses=INPUT_ERRORS)
def api_segment(
    request: Request,
    match_id: int,
    start_ms: int = Query(0, ge=0),
    duration_ms: int = Query(30000, ge=1000, le=120000),
    include_pose: bool = False,
    timebase: Timebase = "match",
    period: int | None = Query(None, ge=1, le=5),
) -> Response:
    """Tracking frames (and optionally measured pose) for a bounded window of up to 120 s."""
    # Encode once in the request worker. Traversing every joint on the ASGI
    # event loop would delay concurrent playback and analysis requests.
    body = orjson.dumps(
        tracking_segment(match_id, start_ms, duration_ms, include_pose=include_pose, timebase=timebase, period=period)
    )
    headers = {"Vary": "Accept-Encoding"}
    if len(body) >= SEGMENT_GZIP_MIN_BYTES and _accepts_gzip(request):
        body = gzip.compress(body, compresslevel=1, mtime=0)
        headers["Content-Encoding"] = "gzip"
    return Response(body, media_type="application/json", headers=headers)


@app.get("/api/matches/{match_id}/events", response_model=None, responses=INPUT_ERRORS)
def api_match_events(
    match_id: int,
    period: int | None = Query(None, ge=1, le=5),
    event_type: str | None = Query(None, min_length=1, max_length=80),
    player_id: int | None = Query(None, ge=1),
    clock_ms: int | None = Query(None, ge=0),
    offset: int = Query(0, ge=0),
    limit: int = Query(24, ge=1, le=100),
) -> dict[str, Any]:
    """Browse processed Dynamic Events without exposing raw files."""
    return match_events(
        match_id,
        period=period,
        event_type=event_type,
        player_id=player_id,
        clock_ms=clock_ms,
        offset=offset,
        limit=limit,
    )


@app.get("/api/matches/{match_id}/players/{player_id}/snapshot", response_model=None, responses=INPUT_ERRORS)
def api_player_snapshot(
    match_id: int,
    player_id: int,
    timestamp_ms: int = Query(..., ge=0),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
) -> dict[str, Any]:
    """One player's state, pose features and DRS at a moment."""
    return player_snapshot(match_id, player_id, timestamp_ms, period=period, timebase=timebase)


@app.get("/api/matches/{match_id}/players/{player_id}/timeline", response_model=None, responses=INPUT_ERRORS)
def api_player_timeline(
    match_id: int,
    player_id: int,
    center_ms: int = Query(..., ge=0),
    window_ms: int = Query(30000, ge=5000, le=120000),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
) -> dict[str, Any]:
    """One player's time series around a centre time (5–120 s window)."""
    return player_timeline(match_id, player_id, center_ms, window_ms, period=period, timebase=timebase)


@app.get("/api/matches/{match_id}/context", response_model=None, responses=INPUT_ERRORS)
def api_context(
    match_id: int,
    timestamp_ms: int = Query(..., ge=0),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
) -> dict[str, Any]:
    """Events and phase of play around a moment."""
    return event_context(match_id, timestamp_ms, period=period, timebase=timebase)


@app.get("/api/matches/{match_id}/performance-review", response_model=None, responses=INPUT_ERRORS)
def api_performance_review(match_id: int) -> dict[str, Any]:
    """Whole-match physical-demand review (demo model, non-medical)."""
    require_configured_match(match_id)
    return performance_review(match_id)


@app.get("/api/matches/{match_id}/players/{player_id}/running-posture", response_model=None, responses=INPUT_ERRORS)
def api_running_posture(match_id: int, player_id: int) -> dict[str, Any]:
    """Describe common measured running postures for one player."""
    require_configured_match(match_id)
    return player_running_posture(match_id, player_id)


def warm_episode_cache() -> None:
    """Precompute the match layers and curated Studio episodes, so first visits do not wait (docs/user-guide.md)."""
    from pose2pitch.api.analytics import episode_list
    from pose2pitch.data.db import connect
    from pose2pitch.match.episodes import build_episode
    from pose2pitch.match.insights import build_insights

    try:
        warm_layers()
        for match_id in SETTINGS["matches"]:
            episode_list(match_id)
        cards = build_insights(connect)["cards"]
        with connect() as con:
            for card in cards:
                if card.get("episode_id"):
                    build_episode(con, card["match_id"], card["episode_id"])
    except Exception as exc:  # warm-up is an optimization; never block or crash the server
        print(f"[warm-up] episode cache not warmed: {exc}")


def _open_browser_later(url: str) -> None:
    """Open the browser shortly after the server has started."""
    time.sleep(1.2)
    webbrowser.open(url)


def main() -> None:
    """Command-line entry point: parse host, port and `--open`, warm the cache, run uvicorn."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=SETTINGS["server"]["host"])
    parser.add_argument("--port", type=int, default=int(SETTINGS["server"]["port"]))
    parser.add_argument("--open", action="store_true", dest="open_browser")
    args = parser.parse_args()
    url = f"http://{args.host}:{args.port}"
    restored = restore_published_records()
    if restored:
        print(f"Restored {len(restored)} published experiment records into outputs/experiments/")
    if args.open_browser:
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()
    threading.Thread(target=warm_episode_cache, daemon=True).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
