"""Presentation identity matching. Never used by analytical computations."""

from pathlib import Path
import unicodedata


def full_name(player: dict) -> str:
    name = " ".join(f"{player.get('first_name') or ''} {player.get('last_name') or ''}".split())
    return name or player.get("short_name") or str(player["id"])


def name_key(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value).casefold() if c.isalnum())


def match_photo(player: dict, files: list[Path], aliases: list[str]) -> Path | None:
    keys = {name_key(name) for name in [full_name(player), player.get("short_name") or "", *aliases] if name}
    matches = [path for path in files if name_key(path.stem) in keys]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous photos for {full_name(player)}: {[p.name for p in matches]}")
    return matches[0] if matches else None
