"""Precompute bounded playback windows and analytical records from the configured store."""

from __future__ import annotations

import gzip
import hashlib
import os
from pathlib import Path
from typing import Any

from pose2pitch.api import analytics as analytics_api
from pose2pitch.api import live as live_api
from pose2pitch.data import services
from pose2pitch.api import twin as twin_api
from pose2pitch.config import ROOT, SETTINGS
from pose2pitch.data.db import connect, database_path
from pose2pitch.research.model_register import reach_display
from pose2pitch.research.published import restore_published_records
from pose2pitch.portal.documents import Archive, encode
from pose2pitch.space.reachability import MotionParams, reachable_disk

WINDOW = 8000


def export_reach(out: Archive, match: int) -> None:
    """Precompute the same display disks using period-bounded causal velocity from the derived store."""
    settings = reach_display()
    params = MotionParams(
        reaction_s=settings["reaction_s"],
        max_speed_mps=settings["max_speed_mps"],
        max_accel_mps2=settings["max_accel_mps2"],
    )
    with connect() as con:
        periods = services.period_clocks(con, match)
        first = periods[0].clock_start_ms
        start = first
        rows = []
        for half in periods:
            cursor = con.execute(
                """SELECT timestamp_ms,player_id,x_m,y_m,vx_mps,vy_mps FROM player_kinematics_10hz
                   WHERE match_id=? AND period=? AND isfinite(vx_mps) AND isfinite(vy_mps)
                   ORDER BY timestamp_ms, player_id""",
                [match, half.period],
            )
            while batch := cursor.fetchmany(4096):
                for stamp, pid, x, y, vx, vy in batch:
                    clock = stamp + half.offset_ms
                    while clock >= start + WINDOW:
                        out.add(f"reach/{start}", rows)
                        rows = []
                        start += WINDOW
                    disk = reachable_disk((x, y), (vx, vy), settings["horizon_s"], params)
                    if disk is not None:
                        rows.append([clock, pid, *disk[0], disk[1]])
        while start <= periods[-1].clock_end_ms:
            out.add(f"reach/{start}", rows)
            rows = []
            start += WINDOW


def extra_views(out: Archive, match: int, period: int, stamp: int, pid: int) -> None:
    """Capture alternate workspace views at a saved action time."""
    key = f"sample/{period}/{stamp}/{pid}"
    out.add(key + "/vision", analytics_api.vision(match, pid, stamp, period, cell_m=3))
    out.add(key + "/reachability", analytics_api.reachability(match, pid, stamp, period, horizon_ms=1000))
    out.add(key + "/space", analytics_api.space(match, stamp, period, cell_m=3))


def cache_folder(match: int) -> Path:
    """Namespace reusable windows by source, settings and model code."""
    db = database_path()
    version = hashlib.sha256(encode([str(db), db.stat().st_mtime_ns, SETTINGS]))
    for source in sorted((ROOT / "pose2pitch").rglob("*.py")):
        if source.parent.name != "portal":
            version.update(source.read_bytes())
    return ROOT / "data" / "cache" / "portal" / version.hexdigest()[:20] / str(match)


def prepare_window(folder: Path, match: int, start: int) -> Path:
    """Cache one replay window with original measured poses and an aligned control grid."""
    path = folder / f"{start}.gz"
    if not path.exists():
        chunk = services.tracking_segment(match, start, WINDOW, True, "playback")
        chunk["grid"] = live_api.pitch_control(match, start, WINDOW, 400)
        temp = path.with_suffix(f".{os.getpid()}.part")
        temp.write_bytes(gzip.compress(encode(chunk), compresslevel=1, mtime=0))
        temp.replace(path)
    return path


def prepare_windows(match: int) -> list[Path]:
    """Resume a local export without recomputing previously completed playback windows."""
    folder = cache_folder(match)
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    with connect() as con:
        con.execute("SET threads=2")
        con.execute("SET memory_limit='600MB'")
        meta = services.match_meta(match)
        starts = range(meta["min_clock_ms"], meta["max_clock_ms"] + 1, WINDOW)
        for i, start in enumerate(starts):
            paths.append(prepare_window(folder, match, start))
            if i % 40 == 0:
                print(f"{match} replay {i+1}/{len(starts)}", flush=True)
    return paths


def action_key(row: dict[str, Any]) -> tuple[int, int, int | None, int | None]:
    """Use the explorer's defender/target convention for each type of interaction."""
    runner = row["event_type"] == "off_ball_run"
    return (
        row["period"],
        row["timestamp_ms"],
        None if runner else row["player_id"],
        row["player_id"] if runner else row["carrier_id"],
    )


def export_actions(out: Archive, match: int, highlights: bool, extra: list[tuple]) -> None:
    """Store the actual board, its comparisons and exact spatial inputs, never a nearest substitute."""
    listing = analytics_api.episode_list(match)
    actions = twin_api.defensive_twin_episodes(match)
    anatomy = twin_api.defensive_twin_episodes(match, anatomy=True)
    clusters = live_api.duel_clusters(match)
    duels = listing["episodes"]
    rows = actions["episodes"]
    if highlights:
        ids = {e["episode_id"] for e in duels[:3]}
        ids.update(e["event_id"] for e in anatomy["episodes"][:2])
        for period in {e["period"] for e in duels}:
            eligible = [e for e in duels if e["period"] == period and e["pose"]["status"] == "case_eligible"]
            if eligible:
                ids.add(eligible[0]["episode_id"])
        for episode in list(ids):
            ids.update(clusters.get("duels", {}).get(episode, {}).get("neighbours", [])[:3])
        duels = [e for e in duels if e["episode_id"] in ids]
        selected = [r for r in rows if r["event_type"] == "on_ball_engagement" and r["event_id"] in ids]
        for kind in ("off_ball_run", "defensive_phase"):
            for period in sorted({r["period"] for r in rows}):
                selected.extend([r for r in rows if r["period"] == period and r["event_type"] == kind][:3])
        rows = sorted(selected, key=lambda r: (r["period"], r["timestamp_ms"]))
    out.add("episodes", {**listing, "episodes": duels})
    out.add("duel-clusters", clusters)
    out.add("defensive-twin/episodes", {**actions, "episodes": rows})
    keys = dict.fromkeys([action_key(r) for r in rows] + extra)
    out.add("anatomy", {**anatomy, "episodes": [r for r in anatomy["episodes"] if action_key(r) in keys]})
    for i, episode in enumerate(duels):
        eid = episode["episode_id"]
        out.add(f"episodes/{eid}", analytics_api.episode_bundle(match, eid))
        if i % 10 == 0:
            print(f"{match} boards {i+1}/{len(duels)}", flush=True)
    snapshots = []
    for i, (period, stamp, player, target) in enumerate(keys):
        try:
            frame = twin_api.defensive_twin(match, period, stamp, 1000, player, target, 3)
        except (ValueError, KeyError) as error:
            if (period, stamp, player, target) in extra:
                raise
            frame = {"status": "unavailable", "reason": str(error), "period": period, "timestamp_ms": stamp}
        pid = frame.get("selected_player_id") or player
        out.add(f"twin/{i}", frame)
        snapshots.append([period, stamp, pid, target, i])
        if pid is not None and frame.get("status") == "available":
            actual = frame["timestamp_ms"]
            prefix = f"sample/{period}/{actual}/{pid}"
            if prefix not in out.records:
                snap = services.player_snapshot(match, pid, actual, period)
                out.add(prefix, snap)
                out.add(prefix + "/options", analytics_api.options(match, pid, actual, period))
                out.add(prefix + "/timeline", services.player_timeline(match, pid, actual, 30000, period))
                out.add(prefix + "/context", services.event_context(match, actual, period))
                extra_views(out, match, period, actual, pid)
        if i % 10 == 0:
            print(f"{match} action views {i+1}/{len(keys)}", flush=True)
    out.add("snapshots", snapshots)


def documents(out: Archive, match: int, profile: str, extra: list[tuple]) -> None:
    """Capture the same versioned reports and player profiles used by the local server."""
    restore_published_records()
    meta = services.match_meta(match)
    matches = [row for row in services.list_matches() if row["match_id"] == match]
    if out.index["kind"] == "demo":
        meta = {
            **meta,
            "source_kind": "simulation",
            "pose_source": {**meta["pose_source"], "detail": "Simulated movement and joints at 25 Hz."},
        }
        matches = [{**row, "source_kind": "simulation"} for row in matches]
    out.add("meta", meta)
    out.add("matches", matches)
    out.add("health", {"status": "ok", "database_exists": True, "project": "Pose2Pitch"})
    for key, build in (
        ("models", live_api.models),
        ("threat-surface", live_api.threat_surface_endpoint),
        ("provenance", analytics_api.provenance),
        ("defensive-twin/research", twin_api.defensive_twin_research),
    ):
        out.add(key, build())
    for key, load in (
        ("live", live_api.live_match),
        ("passes", live_api.passes),
        ("body-load", live_api.body_load),
        ("report", analytics_api.match_report_endpoint),
        ("performance-review", services.performance_review),
    ):
        out.add(key, load(match))
    out.add("events", services.match_events(match, limit=1_000_000))
    for player in meta["players"]:
        pid = player["player_id"]
        out.add(f"players/{pid}/running-posture", services.player_running_posture(match, pid))
    print(f"{match} reports and profiles ready", flush=True)
    export_actions(out, match, profile == "highlights", extra)


def export_match(path: Path, match: int, profile: str, extra: list[tuple], *, demo: bool = False) -> None:
    """Export a synthetic example or one private match, without starting an HTTP service."""
    with connect() as con, Archive(path, match, "demo" if demo else "private", profile) as out:
        con.execute("SET threads=2")
        con.execute("SET memory_limit='600MB'")
        documents(out, match, profile, extra)
        export_reach(out, match)
        for window in prepare_windows(match):
            out.compressed(f"window/{window.stem}", window.read_bytes())
    print(f"Ready {path} ({path.stat().st_size:,} bytes)", flush=True)
