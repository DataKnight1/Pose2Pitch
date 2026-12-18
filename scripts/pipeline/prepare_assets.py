"""Map optional user-supplied photos/logos to the official SkillCorner roster."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT, settings
from pose2pitch.data.visual_assets import full_name, match_photo


def within(root: Path, path: Path) -> Path:
    """Resolve `path` and refuse it if it escapes `root`.

    Raises:
        ValueError: if the resolved path is outside `root`.
    """
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"Asset path escapes {root}: {path}")
    return resolved


def prepare_assets(dry_run: bool = False) -> dict:
    """Map optional user-supplied photos and club logos to SkillCorner ids under `web/assets/`.

    UI-only (AGENTS.md §1.3): nothing here enters analytics. Returns a summary of matched,
    unmatched and missing assets; `dry_run` writes nothing.
    """
    cfg = settings()
    visual = json.loads((ROOT / "config/visual_assets.json").read_text(encoding="utf-8"))
    photos_root, logos_root = ROOT / "Players", ROOT / "Club Logos"
    output_root = ROOT / "web/assets"
    players = {}
    for match_id in cfg["matches"]:
        source = ROOT / f"data/raw/{match_id}/{match_id}_match.json"
        if not source.exists():
            continue
        for player in json.loads(source.read_text(encoding="utf-8")).get("players", []):
            players[(int(player["team_id"]), int(player["id"]))] = player
    report = {
        "schema_version": "1.0",
        "scope": "UI_ONLY",
        "players": [],
        "teams": [],
        "unmatched_files": [],
        "errors": [],
    }
    claimed = set()
    files_by_team = {}
    plans = []
    for team_id, team in visual["teams"].items():
        directory = within(photos_root, photos_root / team["folder"])
        files_by_team[int(team_id)] = sorted(
            (p for p in directory.glob("*") if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}),
            key=lambda p: p.name,
        )
    for (team_id, player_id), player in sorted(players.items()):
        item = {
            "player_id": player_id,
            "team_id": team_id,
            "name": full_name(player),
            "short_name": player.get("short_name"),
            "status": "missing",
        }
        report["players"].append(item)
        try:
            photo = match_photo(
                player, files_by_team.get(team_id, []), visual["player_aliases"].get(str(player_id), [])
            )
            if photo is None:
                continue
            photo = within(photos_root, photo)
            if photo in claimed:
                raise ValueError(f"Photo assigned to more than one player: {photo}")
            canonical = within(photos_root, photo.with_name(full_name(player) + photo.suffix.lower()))
            if canonical != photo and canonical.exists():
                raise ValueError(f"Will not overwrite existing photo: {canonical}")
            destination = within(output_root, output_root / f"teams/{team_id}/players/{player_id}.webp")
            claimed.add(photo)
            item.update(
                status="matched",
                source=str(canonical.relative_to(ROOT)),
                original_source=str(photo.relative_to(ROOT)),
                url="/assets/" + destination.relative_to(output_root).as_posix(),
            )
            plans.append((photo, canonical, destination))
        except ValueError as error:
            item["status"] = "ambiguous"
            report["errors"].append(str(error))
    report["unmatched_files"] = sorted(
        str(path.relative_to(ROOT))
        for files in files_by_team.values()
        for path in files
        if path.resolve() not in claimed
    )
    for team_id, team in visual["teams"].items():
        source = within(logos_root, logos_root / team["logo"])
        destination = within(output_root, output_root / f"teams/{team_id}/logo.svg")
        item = {"team_id": int(team_id), "status": "missing"}
        report["teams"].append(item)
        if source.exists():
            try:
                tree = ET.parse(source)
                for node in tree.iter():
                    if node.tag.split("}")[-1] in {"script", "foreignObject"} or any(
                        key.lower().startswith("on")
                        or (key.split("}")[-1] == "href" and not value.startswith(("#", "data:image/")))
                        for key, value in node.attrib.items()
                    ):
                        raise ValueError(f"Unsupported active/external SVG content: {source.name}")
                item.update(status="matched", url="/assets/" + destination.relative_to(output_root).as_posix())
                if not dry_run:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, destination)
            except (ValueError, ET.ParseError) as error:
                item["status"] = "invalid"
                report["errors"].append(str(error))
    if not dry_run:
        placeholder = within(photos_root, photos_root / "No Photo.png")
        if placeholder.is_file():
            destination = within(output_root, output_root / "common/no-photo.png")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(placeholder, destination)
        if plans:
            from PIL import Image, ImageOps

            for source, canonical, destination in plans:
                # Decode before renaming; a corrupt input never becomes a served image.
                with Image.open(source) as image:
                    image = ImageOps.exif_transpose(image).convert("RGBA")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    image.save(destination, "WEBP", lossless=True, method=6)
                if source != canonical:
                    source.rename(canonical)
        output_root.mkdir(parents=True, exist_ok=True)
        (output_root / "manifest.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return report


def main() -> None:
    """Command-line entry point: prepare the assets (or `--dry-run`) and print the summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    report = prepare_assets(args.dry_run)
    print(
        json.dumps(
            {
                "photos_matched": sum(p["status"] == "matched" for p in report["players"]),
                "missing_players": [p["name"] for p in report["players"] if p["status"] == "missing"],
                "logos_matched": sum(p["status"] == "matched" for p in report["teams"]),
                "unmatched_photo_files": len(report["unmatched_files"]),
                "errors": report["errors"],
                "dry_run": args.dry_run,
            },
            indent=2,
            ensure_ascii=True,
        )
    )
    if report["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
