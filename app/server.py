"""FastAPI application: static frontend, core `/api` routes and the stable error model (spec 23).

Run with `python -m app.server [--host H] [--port P] [--open]`.
"""

from __future__ import annotations

import argparse
import os
import threading
import time
import webbrowser

import uvicorn
from typing import Any, Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from .config import ROOT, SETTINGS
from .db import database_path
from .analytics_api import router as analytics_router
from .readers import router as readers_router
from .services import (
    event_context,
    list_matches,
    match_meta,
    performance_review,
    player_snapshot,
    player_timeline,
    require_configured_match,
    tracking_segment,
)

# JSON routes return plain documents whose schemas are specified in docs/spec/;
# `response_model=None` keeps their return annotations without adding Pydantic validation.
app = FastAPI(
    title="Pose2Pitch API",
    version="0.3.0",
    description="Pose2Pitch product API over the Defensive Twin research engine.",
)
WEB = ROOT / "web"
REVALIDATE = {"Cache-Control": "no-cache"}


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
app.mount("/readers", RevalidatedStaticFiles(directory=str(WEB / "readers")), name="readers")
app.include_router(readers_router)
app.include_router(analytics_router)

Timebase = Literal["match", "playback"]


def error_response(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    """Stable error model (23_API_CONTRACT.md); `detail` kept for existing clients."""
    return JSONResponse(
        status_code=status,
        content={"detail": message, "error": {"code": code, "message": message, "details": details or {}}},
    )


@app.exception_handler(FileNotFoundError)
async def _missing_store(_request: Request, _exc: FileNotFoundError) -> JSONResponse:
    """Report a missing processed store without disclosing its absolute location."""
    message = "The processed store is not available. Run the project setup to build it."
    return error_response(503, "MATCH_NOT_PROCESSED", message)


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


@app.get("/api/matches/{match_id}/meta", response_model=None)
def api_meta(match_id: int) -> dict[str, Any]:
    """Match metadata: teams, players, periods, playback clock and pose source."""
    return match_meta(match_id)


@app.get("/api/matches/{match_id}/segment", response_model=None)
def api_segment(
    match_id: int,
    start_ms: int = Query(0, ge=0),
    duration_ms: int = Query(30000, ge=1000, le=120000),
    include_pose: bool = False,
    timebase: Timebase = "match",
    period: int | None = Query(None, ge=1, le=5),
) -> dict[str, Any]:
    """Tracking frames (and optionally measured pose) for a bounded window of up to 120 s."""
    return tracking_segment(
        match_id, start_ms, duration_ms, include_pose=include_pose, timebase=timebase, period=period
    )


@app.get("/api/matches/{match_id}/players/{player_id}/snapshot", response_model=None)
def api_player_snapshot(
    match_id: int,
    player_id: int,
    timestamp_ms: int = Query(..., ge=0),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
) -> dict[str, Any]:
    """One player's state, pose features and DRS at a moment."""
    return player_snapshot(match_id, player_id, timestamp_ms, period=period, timebase=timebase)


@app.get("/api/matches/{match_id}/players/{player_id}/timeline", response_model=None)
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


@app.get("/api/matches/{match_id}/context", response_model=None)
def api_context(
    match_id: int,
    timestamp_ms: int = Query(..., ge=0),
    period: int | None = Query(None, ge=1, le=5),
    timebase: Timebase = "match",
) -> dict[str, Any]:
    """Events and phase of play around a moment."""
    return event_context(match_id, timestamp_ms, period=period, timebase=timebase)


@app.get("/api/matches/{match_id}/performance-review", response_model=None)
def api_performance_review(match_id: int) -> dict[str, Any]:
    """Whole-match physical-demand review (demo model, non-medical)."""
    require_configured_match(match_id)
    return performance_review(match_id)


def warm_episode_cache() -> None:
    """Precompute the curated Match Studio episodes once, so the first visit does not wait (spec 32)."""
    from .db import connect
    from .episodes import build_episode
    from .insights import build_insights

    try:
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
    if args.open_browser:
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()
    threading.Thread(target=warm_episode_cache, daemon=True).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
