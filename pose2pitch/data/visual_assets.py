"""Presentation identity matching. Never used by analytical computations."""

from pathlib import Path
import unicodedata


def full_name(player: dict) -> str:
    """Display name from SkillCorner first and last name, falling back to the short name or id."""
    name = " ".join(f"{player.get('first_name') or ''} {player.get('last_name') or ''}".split())
    return name or player.get("short_name") or str(player["id"])


def name_key(value: str) -> str:
    """Accent-, case- and punctuation-insensitive key used to match photo file names to players."""
    return "".join(c for c in unicodedata.normalize("NFKD", value).casefold() if c.isalnum())


def match_photo(player: dict, files: list[Path], aliases: list[str]) -> Path | None:
    """The user-supplied photo whose file name matches the player's names or aliases, or `None`.

    Raises:
        ValueError: if more than one file matches.
    """
    keys = {name_key(name) for name in [full_name(player), player.get("short_name") or "", *aliases] if name}
    matches = [path for path in files if name_key(path.stem) in keys]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous photos for {full_name(player)}: {[p.name for p in matches]}")
    return matches[0] if matches else None
