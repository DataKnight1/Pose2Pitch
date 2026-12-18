"""Build the public portal from application code, public results and a new synthetic database."""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import posixpath
import re
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT

WEB = ROOT / "web"
PORTAL = WEB / "portal"


def demonstration(folder: Path) -> bytes:
    """Process a synthetic game in isolation. Never open the configured live store or accept an input package."""
    import duckdb

    sys.path[:0] = [str(ROOT / "scripts" / "pipeline"), str(ROOT / "scripts" / "portal")]
    import process_data as pipeline
    import portal_simulation as fixture

    from pose2pitch import config
    from pose2pitch.data import derived_store
    from pose2pitch.match import episodes
    from pose2pitch.api import live as live_api
    from pose2pitch.portal import export as portal_export
    from pose2pitch.data import services

    match = fixture.MATCH_ID
    db = folder / "demo.duckdb"
    fixture.write(folder)
    settings = {"database_path": str(db), "matches": [match]}
    with (
        patch.object(pipeline, "ROOT", folder),
        patch.dict(config.SETTINGS, settings),
        patch.object(episodes, "CACHE_DIR", folder / "episodes"),
        patch.object(live_api, "CACHE_DIR", folder / "layers"),
        patch.object(portal_export, "cache_folder", lambda _: folder / "windows"),
    ):
        with duckdb.connect(str(db)) as con:
            pipeline.init_schema(con)
            pipeline.process_match(con, match, pose_source="sample")
            for table in derived_store.TABLES:
                derived_store.materialize(con, table, match)
        services._CLOCK_CACHE.clear()
        path = folder / "demo.p2p"
        portal_export.export_match(path, match, "full", [], demo=True)
        services._CLOCK_CACHE.clear()
        archive = path.read_bytes()
        verify_simulation(archive, fixture.metadata())
        return archive


def verify_simulation(archive: bytes, expected: dict) -> None:
    """Check the embedded identity and all replay windows before creating any public file."""
    size = int.from_bytes(archive[-12:-8], "little")
    index = json.loads(archive[-12 - size : -12])
    if index["kind"] != "demo" or index["match_id"] != expected["id"]:
        raise ValueError("Only the generated simulation can be published")
    roster = {p["id"] for p in expected["players"]}
    records = index["records"]
    if "meta" not in records or not any(key.startswith("window/") for key in records):
        raise ValueError("Missing simulation metadata or replay")
    for key, (start, length, raw_size, digest) in records.items():
        blob = archive[start : start + length]
        if hashlib.sha256(blob).hexdigest() != digest:
            raise ValueError("Corrupt simulation record")
        raw = gzip.decompress(blob)
        if len(raw) != raw_size:
            raise ValueError("Unexpected simulation record size")
        if key == "defensive-twin/research":
            if re.search(rb'"(?:player_id|event_id|timestamp_ms)"\s*:', raw):
                raise ValueError("Only aggregate research can accompany the simulation")
        elif any(int(mid) != expected["id"] for mid in re.findall(rb'"match_id"\s*:\s*"?(\d+)', raw)):
            raise ValueError("Unexpected match in simulation record")
        if key != "meta" and not key.startswith("window/"):
            continue
        data = json.loads(raw)
        if data["match_id"] != expected["id"]:
            raise ValueError("Unexpected match in simulation")
        if key == "meta":
            if data["source_kind"] != "simulation" or {p["player_id"] for p in data["players"]} != roster:
                raise ValueError("Unexpected simulation roster")
        elif any({p["player_id"] for p in frame["players"]} != roster for frame in data["frames"]) or any(
            pose["player_id"] not in roster for pose in data["pose_samples"]
        ):
            raise ValueError("Unexpected participant in replay")


def data_uri(kind: str, data: bytes) -> str:
    """Embed a fixed public asset."""
    return f"data:{kind};base64," + base64.b64encode(data).decode("ascii")


def inline_assets(text: str) -> str:
    """Replace optional player and team URLs with neutral assets before the browser sees them."""
    text = re.sub(r"/assets/teams/[^'\"\x60\s]+/players/[^'\"\x60\s]+", "/assets/common/fallback-player.svg", text)
    text = re.sub(r"/assets/teams/[^'\"\x60\s]+", "/assets/common/fallback-team.svg", text)
    text = text.replace("/assets/common/no-photo.png", "/assets/common/fallback-player.svg")
    for item in (
        "common/fallback-player.svg",
        "common/fallback-team.svg",
        "brand/symbol.svg",
        "brand/icon.svg",
        "brand/wordmark.svg",
        "fonts/archivo-latin.woff2",
    ):
        url = "/assets/" + item
        if url in text:
            kind = "font/woff2" if item.endswith("woff2") else "image/svg+xml"
            text = text.replace(url, data_uri(kind, (WEB / url[1:]).read_bytes()))
    return text


def modules() -> dict[str, str]:
    """Bundle the reachable ES module graph in an import map, including the dynamic imports."""
    imports: dict[str, str] = {}
    pending = ["js/main.js", "portal/launch.js"]
    while pending:
        path = pending.pop()
        if "portal/" + path in imports:
            continue
        if not re.fullmatch(r"(?:js/(?:vendor/)?|portal/)[\w.-]+\.js", path):
            raise ValueError(f"Unexpected module {path}")
        src = (WEB / path).read_text(encoding="utf-8")

        def link(match: re.Match[str]) -> str:
            """Resolve imports relative to the source file, independent of the Pages base path."""
            child = posixpath.normpath(posixpath.join(posixpath.dirname(path), match[3]))
            pending.append(child)
            return match[1] + match[2] + "portal/" + child + match[2]

        src = re.sub(r"""(\bfrom\s*|\bimport\s*\(?\s*)(['"])(\.[./][\w./-]+\.js)\2""", link, src)
        imports["portal/" + path] = data_uri("text/javascript", inline_assets(src).encode())
    return imports


def portal_html(demo: bytes) -> str:
    """Create one portable document with no external image, font, API or module requests."""
    page = (WEB / "index.html").read_text(encoding="utf-8")
    page = page.replace('<html lang="en">', '<html lang="en" data-library>')
    page = page.replace(
        "if (!location.hash) document.documentElement.dataset.entering",
        'if (!location.hash && !document.documentElement.hasAttribute("data-library")) '
        "document.documentElement.dataset.entering",
    )
    page = page.replace(
        '<meta charset="utf-8" />',
        """<meta charset="utf-8" />
  <meta name="referrer" content="no-referrer">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' data:;
    style-src 'unsafe-inline'; font-src data:; img-src data: blob: file:; worker-src 'self'; connect-src 'none';
    base-uri 'none'; form-action 'none'; object-src 'none'">""",
    )
    page = re.sub(r'<link rel="preload".*?/>', "", page)
    page = re.sub(
        r'<link rel="stylesheet" href="/(css/[\w-]+\.css)" />',
        lambda m: "<style>" + (WEB / m[1]).read_text(encoding="utf-8") + "</style>",
        page,
    )
    css = (PORTAL / "portal.css").read_text(encoding="utf-8")
    page = page.replace("</head>", f"<style>{css}</style></head>")
    page = page.replace("<body>", "<body>" + (PORTAL / "library.html").read_text(encoding="utf-8"))
    page = page.replace('href="#/findings"', 'href="#/lab/models"')
    page = inline_assets(page)
    lucide = data_uri("text/javascript", (WEB / "js/vendor/lucide.min.js").read_bytes())
    page = page.replace("/js/vendor/lucide.min.js", lucide)
    graph = json.dumps({"imports": modules()}, separators=(",", ":"))
    demo64 = base64.b64encode(demo).decode("ascii")
    entry = f"""<script type="importmap">{graph}</script>
    <script type="application/octet-stream" id="samplePackage">{demo64}</script>
    <script type="module">import 'portal/portal/launch.js';</script>"""
    page = page.replace('<script type="module" src="/js/main.js"></script>', entry)
    scripts = re.findall(r'<script(?: type="(?:module|importmap)")?>(.*?)</script>', page, re.S)
    hashes = " ".join(
        "'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in scripts
    )
    return page.replace("script-src 'unsafe-inline'", "script-src " + hashes)


FILM_FILES: tuple[str, ...] = ("index.html", "pose2pitch-film.mp4", "film-poster.jpg")


def copy_film(out: Path) -> None:
    """Copy the film page, its video and poster into ``out/film`` and nothing else.

    Parameters
    ----------
    out : Path
        The portal output folder.
    """
    target: Path = out / "film"
    target.mkdir(exist_ok=True)
    if target.is_symlink() or {p.name for p in target.iterdir()} - set(FILM_FILES):
        raise RuntimeError("Unexpected content in portal-dist/film. Build in a clean checkout.")
    for name in FILM_FILES:
        source: Path = WEB / "film" / name
        if not source.is_file() or (target / name).is_symlink():
            raise ValueError(f"Film file missing or not a regular file: {name}")
        shutil.copyfile(source, target / name)


def build(out: Path) -> None:
    """Assemble the public viewer, its licences and the film page; refuse mixed output directories."""
    out.mkdir(exist_ok=True)
    if out.is_symlink() or {p.name for p in out.iterdir()} - {"index.html", "sw.js", "licenses.txt", "film"}:
        raise RuntimeError("Unexpected content in portal-dist. Build in a clean checkout.")
    with tempfile.TemporaryDirectory() as tmp:
        page = portal_html(demonstration(Path(tmp)))
    version = hashlib.sha256(page.encode()).hexdigest()[:20]
    worker = (PORTAL / "sw.js").read_text(encoding="utf-8").replace("__VERSION__", version)
    licenses = [
        "js/vendor/LICENSE.three",
        "js/vendor/LICENSE.lucide",
        "js/vendor/material-symbols-LICENSE.txt",
        "assets/fonts/OFL.txt",
    ]
    notices = [(ROOT / "LICENSE.md").read_text(encoding="utf-8")]
    notices.extend((WEB / entry).read_text(encoding="utf-8") for entry in licenses)
    for name, value in (("index.html", page), ("sw.js", worker), ("licenses.txt", "\n\n".join(notices))):
        if (out / name).is_symlink():
            raise ValueError("Output must be a regular file")
        (out / name).write_text(value, encoding="utf-8", newline="\n")
    copy_film(out)
    print(f"Portal ready at {out / 'index.html'}")


def main() -> None:
    """Build only in the designated, ignored output folder."""
    argparse.ArgumentParser(description=__doc__).parse_args()
    build(ROOT / "portal-dist")


if __name__ == "__main__":
    main()
