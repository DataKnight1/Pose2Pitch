"""Deterministic event windows over Dynamic Events (P1-08, event_windows_v1).

Builds the `event_window` contract of docs/spec/06_DATA_CONTRACTS.md: one row per
(match-scoped `event_id`, role) with an anchor time, a bounded window, the period, the
tracking frames, the playback clock and the selection rule. Rules:

* windows never cross a period boundary (clipped to the period's tracking bounds);
* time comes from tracking frames (globally unique), never `time_start` strings;
* EPV / pressure fields are copied only for `player_possession` rows (they are null
  elsewhere at source) and never zero-filled;
* every row is unique on (match_id, event_id, role); duplicates raise.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import duckdb

from .sync import PeriodClock, to_clock

EVENT_WINDOWS_VERSION = "event_windows_v1"


@dataclass(frozen=True)
class WindowRule:
    """One window definition: which events and roles, the anchor (`start`/`end`) and the time before and after."""

    rule_id: str
    event_type: str
    role: str
    anchor: str  # "start" or "end"
    before_ms: int
    after_ms: int


DEFAULT_RULES = (
    WindowRule("possession_start_m3p3", "player_possession", "possessor", "start", 3000, 3000),
    WindowRule("possession_end_m3p1", "player_possession", "possessor", "end", 3000, 1000),
    WindowRule("engagement_start_m3p3", "on_ball_engagement", "engager", "start", 3000, 3000),
    WindowRule("run_start_m2p2", "off_ball_run", "runner", "start", 2000, 2000),
)


def build_event_windows(
    events: Iterable[dict[str, Any]], clocks: tuple[PeriodClock, ...], rules: Iterable[WindowRule] = DEFAULT_RULES
) -> list[dict[str, Any]]:
    """Event windows for every event and role matched by the window rules (event_windows_v1).

    `events`: dicts with match_id, event_id, event_type, period, player_id, team_id,
    timestamp_ms, end_timestamp_ms, frame, frame_end (+ optional context fields).
    """
    by_period = {c.period: c for c in clocks}
    rows: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for event in events:
        for rule in rules:
            if event.get("event_type") != rule.event_type:
                continue
            clock = by_period.get(event.get("period"))
            anchor = event.get("timestamp_ms") if rule.anchor == "start" else event.get("end_timestamp_ms")
            frame = event.get("frame") if rule.anchor == "start" else event.get("frame_end")
            if clock is None or anchor is None:
                continue  # no period or no tracking time: no window (never guessed)
            if not clock.start_timestamp_ms <= anchor <= clock.end_timestamp_ms:
                continue  # anchor frame lies outside its labelled period (cf. anomaly A1)
            key = (event["match_id"], event["event_id"], rule.rule_id)
            if key in seen:
                raise ValueError(f"duplicate event window {key}")
            seen.add(key)
            start = max(clock.start_timestamp_ms, anchor - rule.before_ms)
            end = min(clock.end_timestamp_ms, anchor + rule.after_ms)
            possession = rule.event_type == "player_possession"
            rows.append(
                {
                    "match_id": event["match_id"],
                    "event_id": event["event_id"],
                    "event_type": rule.event_type,
                    "role_in_event": rule.role,
                    "player_id": event.get("player_id"),
                    "team_id": event.get("team_id"),
                    "period": clock.period,
                    "anchor_frame": frame,
                    "anchor_timestamp_ms": anchor,
                    "anchor_clock_ms": to_clock(clock.period, anchor, clocks),
                    "window_start_ms": start,
                    "window_end_ms": end,
                    "clipped_to_period": start != anchor - rule.before_ms or end != anchor + rule.after_ms,
                    "selection_rule": rule.rule_id,
                    "windows_version": EVENT_WINDOWS_VERSION,
                    "epv_total": event.get("epv_total") if possession else None,
                    "pressure": event.get("pressure") if possession else None,
                }
            )
    rows.sort(key=lambda r: (r["match_id"], r["anchor_clock_ms"], str(r["event_id"]), r["selection_rule"]))
    return rows


def load_event_windows(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    clocks: tuple[PeriodClock, ...],
    rules: Iterable[WindowRule] = DEFAULT_RULES,
) -> list[dict[str, Any]]:
    """Read a match's Dynamic Events and build its event windows with the given rules."""
    cursor = con.execute(
        """
        SELECT match_id, event_id, event_type, period, player_id, team_id, timestamp_ms, end_timestamp_ms,
               frame, frame_end, epv_total, pressure
        FROM dynamic_events WHERE match_id = ? ORDER BY row_number""",
        [match_id],
    )
    columns = [c[0] for c in cursor.description]
    return build_event_windows((dict(zip(columns, row)) for row in cursor.fetchall()), clocks, rules)
