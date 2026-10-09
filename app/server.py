from __future__ import annotations

import argparse
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT, SETTINGS
from .db import database_path
from .readers import router as readers_router
from .services import (
    event_context,
    list_matches,
    match_meta,
    performance_review,
    player_snapshot,
    player_timeline,
    tracking_segment,
)

app = FastAPI(title="Defensive Twin API", version="0.1.0")
WEB = ROOT / "web"
app.mount("/css", StaticFiles(directory=str(WEB / "css")), name="css")
app.mount("/js", StaticFiles(directory=str(WEB / "js")), name="js")
app.mount("/assets", StaticFiles(directory=str(WEB / "assets")), name="assets")
app.mount("/readers", StaticFiles(directory=str(WEB / "readers")), name="readers")
app.include_router(readers_router)


@app.get("/")
def index():
    return FileResponse(str(WEB / "index.html"))


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "database_exists": database_path().exists(),
        "database": str(database_path()),
        "project": SETTINGS["project_name"],
    }


@app.get("/api/matches")
def api_matches():
    try:
        return list_matches()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/matches/{match_id}/meta")
def api_meta(match_id: int):
    try:
        return match_meta(match_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/matches/{match_id}/segment")
def api_segment(
    match_id: int,
    start_ms: int = Query(0, ge=0),
    duration_ms: int = Query(30000, ge=1000, le=120000),
    include_pose: bool = False,
):
    try:
        return tracking_segment(match_id, start_ms, duration_ms, include_pose=include_pose)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/matches/{match_id}/players/{player_id}/snapshot")
def api_player_snapshot(match_id: int, player_id: int, timestamp_ms: int = Query(..., ge=0)):
    try:
        return player_snapshot(match_id, player_id, timestamp_ms)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/matches/{match_id}/players/{player_id}/timeline")
def api_player_timeline(
    match_id: int,
    player_id: int,
    center_ms: int = Query(..., ge=0),
    window_ms: int = Query(30000, ge=5000, le=120000),
):
    return player_timeline(match_id, player_id, center_ms, window_ms)


@app.get("/api/matches/{match_id}/context")
def api_context(match_id: int, timestamp_ms: int = Query(..., ge=0)):
    return event_context(match_id, timestamp_ms)


@app.get("/api/matches/{match_id}/performance-review")
def api_performance_review(match_id: int):
    try:
        return performance_review(match_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _open_browser_later(url: str):
    time.sleep(1.2)
    webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=SETTINGS["server"]["host"])
    parser.add_argument("--port", type=int, default=int(SETTINGS["server"]["port"]))
    parser.add_argument("--open", action="store_true", dest="open_browser")
    args = parser.parse_args()
    url = f"http://{args.host}:{args.port}"
    if args.open_browser:
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
