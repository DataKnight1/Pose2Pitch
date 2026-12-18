"""Reproducible SkillCorner source audit.

Streams the raw files once, applies the source contracts (pose2pitch/data/contracts.py) and
recomputes every quantitative fact quoted in docs/data/SKILLCORNER_DATA_AUDIT.md:

    python scripts/pipeline/audit_sources.py            # writes outputs/audit/source_audit.json

Raw files are read-only inputs. The report contains counts and statistics only.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT, settings

from pose2pitch.data.contracts import (
    CONTRACT_VERSION,
    summarize,
    validate_event_row,
    validate_match_metadata,
    validate_phase_row,
    validate_pose_frame,
    validate_tracking_frame,
)
from pose2pitch.body.orientation import angular_difference_deg, chirality_forward_deg, head_direction, joint
from pose2pitch.space.pitch_geometry import event_xy_to_tracking

CFG = settings()


def ms(stamp: str | None) -> int | None:
    """Milliseconds from an `HH:MM:SS.ff` timestamp, or `None`."""
    if stamp is None:
        return None
    h, m, s = stamp.split(":")
    return int(round((int(h) * 3600 + int(m) * 60 + float(s)) * 1000))


def quantiles(values: list[float]) -> dict | None:
    """Count, median and selected quantiles of the values, or `None` when empty."""
    if not values:
        return None
    v = sorted(values)
    pick = lambda q: v[min(len(v) - 1, int(q * len(v)))]  # noqa: E731
    return {
        "n": len(v),
        "median": round(statistics.median(v), 4),
        "p90": round(pick(0.9), 4),
        "p95": round(pick(0.95), 4),
        "max": round(v[-1], 4),
    }


def audit_match(match_id: int, raw: Path) -> dict:
    """Apply the source contracts to one match's raw files and measure the facts quoted in the data audit."""
    meta = json.loads((raw / f"{match_id}_match.json").read_text(encoding="utf-8"))
    pitch = (float(meta["pitch_length"]), float(meta["pitch_width"]))
    report: dict = {
        "match_id": match_id,
        "metadata_issues": summarize(validate_match_metadata(meta)),
        "home_team_side": meta.get("home_team_side"),
    }
    events = list(csv.DictReader((raw / f"{match_id}_dynamic_events.csv").open(encoding="utf-8-sig", newline="")))
    phases = list(csv.DictReader((raw / f"{match_id}_phases_of_play.csv").open(encoding="utf-8-sig", newline="")))
    wanted = defaultdict(dict)  # frame -> {player_id: (x, y, side)}
    for row in events:
        if row.get("event_type") == "player_possession" and row.get("x_start") not in ("", None):
            wanted[int(row["frame_start"])][int(row["player_id"])] = (
                float(row["x_start"]),
                float(row["y_start"]),
                row["attacking_side"],
            )

    issues = Counter()
    bounds: dict[int, list] = {}
    stamps = defaultdict(set)
    irregular = null_period = rows = detected = players_total = empty_frames = 0
    previous: dict[int, tuple[int, int]] = {}
    unmirror = defaultdict(list)
    with (raw / f"{match_id}_tracking_extrapolated.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            record = json.loads(line)
            rows += 1
            for issue in validate_tracking_frame(record, pitch):
                issues[(issue.severity, issue.code)] += 1
            period, stamp = record.get("period"), ms(record.get("timestamp"))
            if period is None:
                null_period += 1
                continue
            frame = record["frame"]
            b = bounds.setdefault(period, [frame, frame, stamp, stamp])
            b[1], b[3] = frame, stamp
            stamps[stamp].add(period)
            if period in previous and stamp - previous[period][1] != 100 * (frame - previous[period][0]):
                irregular += 1
            previous[period] = (frame, stamp)
            players = record.get("player_data") or []
            empty_frames += not players
            for p in players:
                players_total += 1
                detected += bool(p.get("is_detected"))
                hit = wanted.get(frame, {}).get(p.get("player_id"))
                if hit:
                    xy = event_xy_to_tracking(hit[0], hit[1], hit[2])
                    unmirror[hit[2]].append(math.hypot(xy[0] - p["x"], xy[1] - p["y"]))
    report["tracking"] = {
        "rows": rows,
        "null_period_rows": null_period,
        "empty_player_frames": empty_frames,
        "periods": {
            str(p): {"start_frame": b[0], "end_frame": b[1], "start_ms": b[2], "end_ms": b[3]}
            for p, b in sorted(bounds.items())
        },
        "timestamps_in_multiple_periods": sum(1 for s in stamps.values() if len(s) > 1),
        "irregular_steps": irregular,
        "player_detected_share": round(detected / players_total, 4) if players_total else None,
        "contract_issues": {f"{sev}:{code}": n for (sev, code), n in sorted(issues.items())},
    }
    event_issues = Counter()
    epv_by_type = Counter()
    for row in events:
        for issue in validate_event_row(row):
            event_issues[f"{issue.severity}:{issue.code}"] += 1
        if row.get("possession_epv_total") not in ("", None):
            epv_by_type[row["event_type"]] += 1
    period_end = {p: b[1] for p, b in bounds.items()}
    crossing = [
        int(r["index"])
        for r in phases
        if r.get("frame_end") and int(r["period"]) in period_end and int(r["frame_end"]) > period_end[int(r["period"])]
    ]
    report["dynamic_events"] = {
        "rows": len(events),
        "event_types": dict(Counter(r["event_type"] for r in events)),
        "duplicate_event_ids": len(events) - len({r["event_id"] for r in events}),
        "possession_epv_populated_by_type": dict(epv_by_type),
        "contract_issues": dict(event_issues),
        "unmirrored_xy_vs_tracking_m": {side: quantiles(v) for side, v in unmirror.items()},
    }
    phase_issues = Counter(f"{i.severity}:{i.code}" for r in phases for i in validate_phase_row(r))
    report["phases_of_play"] = {
        "rows": len(phases),
        "contract_issues": dict(phase_issues),
        "phases_crossing_period_end": crossing,
    }
    return report


def audit_pose_sample(path: Path, raw_root: Path) -> dict:
    """Contract issues and tracking alignment of the official one-phase pose sample."""
    records = [json.loads(line) for line in gzip.open(path, "rt", encoding="utf-8")]
    match_id = int(path.name.split("_")[1])
    issues = Counter(f"{i.severity}:{i.code}" for r in records for i in validate_pose_frame(r))
    frames = {r["frame"] for r in records}
    tracking_frames = {f * 2 // 5 for f in frames if f % 5 == 0}
    tracking = {}
    with (raw_root / str(match_id) / f"{match_id}_tracking_extrapolated.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            record = json.loads(line)
            if record["frame"] in tracking_frames:
                tracking[record["frame"]] = record
    ts_diff, xy_diff, hip_vs_pose, hip_vs_track, det_mismatch = [], [], [], [], 0
    shoulder_hip, shoulder_head = [], []
    entries = with_joints = 0
    for record in records:
        exact = tracking.get(record["frame"] * 2 // 5) if record["frame"] % 5 == 0 else None
        if exact:
            ts_diff.append(ms(record["timestamp"]) - ms(exact["timestamp"]))
        tp = {p["player_id"]: p for p in (exact or {}).get("player_data", [])}
        for p in record["player_data"]:
            entries += 1
            joints = p.get("joints")
            q = tp.get(p["player_id"])
            if q:
                xy_diff.append(math.hypot(p["x"] - q["x"], p["y"] - q["y"]))
                det_mismatch += p["is_detected"] != q["is_detected"]
            if not joints:
                continue
            with_joints += 1
            hip = joint(joints, "midHip")
            if hip:
                hip_vs_pose.append(math.hypot(hip.x - p["x"], hip.y - p["y"]))
                if q:
                    hip_vs_track.append(math.hypot(hip.x - q["x"], hip.y - q["y"]))
            ls, rs, lh, rh = (joint(joints, n) for n in ("lShoulder", "rShoulder", "lHip", "rHip"))
            head = head_direction(joints)
            if ls and rs and lh and rh:
                s, h = chirality_forward_deg(ls, rs), chirality_forward_deg(lh, rh)
                if s is not None and h is not None:
                    shoulder_hip.append(angular_difference_deg(s, h))
                if s is not None and head:
                    shoulder_head.append(angular_difference_deg(s, head["deg"]))

    def agreement(values: list[float]) -> dict[str, Any] | None:
        """Median and share below 45° of the facing disagreements, or `None` when empty."""
        return (
            None
            if not values
            else {
                "n": len(values),
                "median_deg": round(statistics.median(values), 2),
                "share_below_45": round(sum(v < 45 for v in values) / len(values), 4),
                "share_above_135": round(sum(v > 135 for v in values) / len(values), 4),
            }
        )

    return {
        "file": path.name,
        "match_id": match_id,
        "frames": len(records),
        "player_entries": entries,
        "entries_with_joints": with_joints,
        "contract_issues": dict(issues),
        "exact_alignment_frames": len(ts_diff),
        "exact_alignment_timestamp_diff_ms": sorted(set(ts_diff)),
        "pose_xy_vs_tracking_xy_m": quantiles(xy_diff),
        "is_detected_mismatch": det_mismatch,
        "midhip_vs_pose_xy_m": quantiles(hip_vs_pose),
        "midhip_vs_tracking_xy_m": quantiles(hip_vs_track),
        "chirality_agreement": {
            "shoulder_vs_hip": agreement(shoulder_hip),
            "shoulder_vs_label_free_head": agreement(shoulder_head),
        },
    }


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: audit every configured match and the pose sample, write the JSON report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--out", type=Path, default=ROOT / "outputs" / "audit" / "source_audit.json")
    args = parser.parse_args(argv)
    report = {
        "contract_version": CONTRACT_VERSION,
        "upstream_revision": CFG["downloads"]["github_revision"],
        "matches": [],
        "pose_sample": None,
    }
    for match_id in CFG["matches"]:
        print(f"auditing {match_id} ...", flush=True)
        report["matches"].append(audit_match(match_id, args.raw / str(match_id)))
    samples = sorted((args.raw / "bodypose_sample").glob("sample_*.jsonl.gz"))
    if samples:
        report["pose_sample"] = audit_pose_sample(samples[0], args.raw)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    errors = sum(
        n
        for m in report["matches"]
        for section in ("tracking", "dynamic_events", "phases_of_play")
        for key, n in m[section]["contract_issues"].items()
        if key.startswith("error:")
    )
    errors += sum(
        n for key, n in (report["pose_sample"] or {}).get("contract_issues", {}).items() if key.startswith("error:")
    )
    print(f"wrote {args.out}; contract errors: {errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
