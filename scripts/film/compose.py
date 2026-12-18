"""Compose the Pose2Pitch film from captured frame sequences, kinetic type and the score.

    python compose.py edit.json out.mp4

The edit list holds shots in order. A shot is either captured footage (`frames`, with a crop that
moves from `crop_from` to `crop_to`) or a card (`card`: "number" or "title"). Each shot may carry one
centred line of copy with its own in/out times and a transition into the next shot.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    """Command line: the edit list and the output file."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("edit", type=Path, help="edit list (edit.json)")
    parser.add_argument("out", type=Path, help="output MP4")
    return parser.parse_args()


# Answer --help before loading the film-only packages.
ARGS: argparse.Namespace | None = parse_args() if __name__ == "__main__" else None

import cv2 as cv  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

sys.path.insert(0, str(Path.home() / ".claude" / "skills" / "cinetic-studio" / "scripts"))
import fx  # noqa: E402  (the skill's compositor)

W: int = 1920
H: int = 1080
FPS: int = 30
FONT: Path = Path(__file__).with_name("archivo.ttf")
INK: tuple[int, int, int] = (247, 244, 232)
ACCENT: tuple[int, int, int] = (247, 222, 70)
GROUND: tuple[int, int, int] = (8, 35, 30)


def font(size: int, weight: int = 560, width: int = 100) -> ImageFont.FreeTypeFont:
    """Archivo at a given size, weight and width."""
    face: ImageFont.FreeTypeFont = ImageFont.truetype(str(FONT), size)
    face.set_variation_by_axes([weight, width])
    return face


def text_rgba(text: str, size: int, weight: int = 560, color: tuple[int, int, int] = INK) -> np.ndarray:
    """Premultiplied RGBA crop of one line, padded for blur and travel."""
    face: ImageFont.FreeTypeFont = font(size, weight)
    box: tuple[int, int, int, int] = face.getbbox(text)
    pad: int = 40
    w: int = box[2] - box[0] + 2 * pad
    h: int = box[3] - box[1] + 2 * pad
    img: Image.Image = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((pad - box[0], pad - box[1]), text, font=face, fill=(*color, 255))
    arr: np.ndarray = np.asarray(img).astype(np.float32)
    arr[..., :3] *= arr[..., 3:4] / 255.0
    return arr.astype(np.uint8)


def arrow_rgba(size: int, color: tuple[int, int, int]) -> np.ndarray:
    """Premultiplied right arrow drawn as a shaft and head (the typeface has no arrow glyph)."""
    w: int = int(size * 1.1)
    h: int = size
    img: Image.Image = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw: ImageDraw.ImageDraw = ImageDraw.Draw(img)
    mid: int = h // 2
    stroke: int = max(4, size // 14)
    draw.line([(int(w * 0.18), mid), (int(w * 0.78), mid)], fill=(*color, 255), width=stroke)
    draw.line(
        [(int(w * 0.58), mid - size // 5), (int(w * 0.80), mid), (int(w * 0.58), mid + size // 5)],
        fill=(*color, 255),
        width=stroke,
        joint="curve",
    )
    arr: np.ndarray = np.asarray(img).astype(np.float32)
    arr[..., :3] *= arr[..., 3:4] / 255.0
    return arr.astype(np.uint8)


def pill_rgba(text: str) -> np.ndarray:
    """A small dark rounded tag with light text, readable over any interface."""
    face: ImageFont.FreeTypeFont = font(26, 560)
    box: tuple[int, int, int, int] = face.getbbox(text)
    w: int = box[2] - box[0] + 44
    h: int = box[3] - box[1] + 24
    img: Image.Image = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw: ImageDraw.ImageDraw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [0, 0, w - 1, h - 1], radius=h // 2, fill=(6, 32, 25, 232), outline=(255, 210, 63, 200), width=2
    )
    draw.text((22 - box[0], 12 - box[1]), text, font=face, fill=(*INK, 255))
    arr: np.ndarray = np.asarray(img).astype(np.float32)
    arr[..., :3] *= arr[..., 3:4] / 255.0
    return arr.astype(np.uint8)


def scrim(plate: np.ndarray, center_y: int, height: int, strength: float) -> np.ndarray:
    """Darken a soft horizontal band behind a line of copy."""
    y: np.ndarray = np.arange(H, dtype=np.float32)
    band: np.ndarray = np.exp(-(((y - center_y) / (height / 2)) ** 2)) * strength
    return (plate.astype(np.float32) * (1 - band[:, None, None] * 0.72)).astype(np.uint8)


def smooth(t: float) -> float:
    """Ease in-out on [0, 1]."""
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def footage(shot: dict[str, object], local: int, frames: int) -> np.ndarray:
    """One frame of captured footage, cropped along a moving rectangle and scaled to 1920x1080."""
    folder: Path = Path(str(shot["frames"]))
    files: list[Path] = sorted(folder.glob("*.jpg"))
    offset: int = int(str(shot.get("offset", 0)))
    speed: float = float(str(shot.get("speed", 1.0)))
    index: int = min(len(files) - 1, offset + int(local * speed))
    img: np.ndarray = cv.cvtColor(cv.imread(str(files[index])), cv.COLOR_BGR2RGB)
    a: list[float] = [float(v) for v in shot.get("crop_from", [0, 0, W, H])]
    b: list[float] = [float(v) for v in shot.get("crop_to", a)]
    u: float = smooth(local / max(frames - 1, 1))
    x, y, w, h = (a[i] + (b[i] - a[i]) * u for i in range(4))
    m: np.ndarray = np.array([[W / w, 0, -x * W / w], [0, H / h, -y * H / h]], dtype=np.float32)
    return cv.warpAffine(img, m, (W, H), flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT)


def ground() -> np.ndarray:
    """Brand-green vignette field."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    r: np.ndarray = np.hypot((x - W / 2) / W, (y - H / 2) / H)
    base: np.ndarray = np.array(GROUND, dtype=np.float32)[None, None, :] * (1.35 - 0.9 * r[..., None])
    return np.clip(base, 0, 255).astype(np.uint8)


GROUND_PLATE: np.ndarray | None = None


def number_card(shot: dict[str, object], local: int, frames: int) -> np.ndarray:
    """A count from one value to another, with a label above and a source line below."""
    global GROUND_PLATE
    if GROUND_PLATE is None:
        GROUND_PLATE = ground()
    plate: np.ndarray = GROUND_PLATE.copy()
    t: float = local / FPS
    start, end = float(str(shot["from"])), float(str(shot["to"]))
    u: float = smooth((t - 0.5) / 1.3)
    value: float = start + (end - start) * u
    old: np.ndarray = text_rgba(f"{start:.0f}%", 150, 500, (170, 190, 180))
    new: np.ndarray = text_rgba(f"{value:.0f}%", 230, 720, ACCENT)
    arrow: np.ndarray = arrow_rgba(150, (170, 190, 180))
    label: np.ndarray = text_rgba(str(shot["heading"]), 62, 520)
    note: np.ndarray = text_rgba(str(shot["note"]), 34, 420, (190, 205, 198))
    row_w: int = old.shape[1] + arrow.shape[1] + new.shape[1] - 80
    x0: int = (W - row_w) // 2
    plate = fx.over(plate, fx.rack(label, min(1.0, t / 0.35), shift=(0, 14), sigma=5), ((W - label.shape[1]) // 2, 250))
    plate = fx.over(plate, old, (x0, 520 - old.shape[0] // 2))
    plate = fx.over(plate, arrow, (x0 + old.shape[1] - 40, 520 - arrow.shape[0] // 2))
    plate = fx.over(plate, new, (x0 + old.shape[1] + arrow.shape[1] - 80, 520 - new.shape[0] // 2))
    if t > 1.6:
        plate = fx.over(
            plate, fx.rack(note, min(1.0, (t - 1.6) / 0.3), shift=(0, 10), sigma=4), ((W - note.shape[1]) // 2, 760)
        )
    return plate


def title_card(shot: dict[str, object], local: int, frames: int, art: dict[str, np.ndarray]) -> np.ndarray:
    """The wordmark rising into place, then one or two quiet credit lines."""
    global GROUND_PLATE
    if GROUND_PLATE is None:
        GROUND_PLATE = ground()
    plate: np.ndarray = GROUND_PLATE.copy()
    t: float = local / FPS
    mark: np.ndarray = art["wordmark"]
    plate = fx.over(
        plate,
        fx.rack(mark, min(1.0, t / 0.5), shift=(0, 30), sigma=8),
        ((W - mark.shape[1]) // 2, 400 - mark.shape[0] // 2),
    )
    for i, line in enumerate(shot.get("lines", [])):
        start: float = 0.7 + 0.25 * i
        if t >= start:
            crop: np.ndarray = text_rgba(str(line), 40, 440, (200, 214, 206))
            plate = fx.over(
                plate,
                fx.rack(crop, min(1.0, (t - start) / 0.35), shift=(0, 10), sigma=4),
                ((W - crop.shape[1]) // 2, 610 + 70 * i),
            )
    return plate


def with_copy(plate: np.ndarray, shot: dict[str, object], t: float) -> np.ndarray:
    """Overlay the shot's line(s): arrive with a short focus rack, leave on the cut."""
    for item in shot.get("copy", []):
        text: str = str(item["text"])
        start: float = float(str(item.get("in", 0.15)))
        stop: float = float(str(item.get("out", 99)))
        if not start <= t < stop:
            continue
        size: int = int(str(item.get("size", 76)))
        y: int = int(str(item.get("y", 930)))
        plate = scrim(plate, y, size * 3, float(str(item.get("scrim", 0.85))))
        crop: np.ndarray = text_rgba(text, size, int(str(item.get("weight", 560))))
        patch: np.ndarray = fx.rack(crop, min(1.0, (t - start) / 0.33), shift=(0, 16), sigma=5)
        plate = fx.over(plate, patch, ((W - crop.shape[1]) // 2, y - crop.shape[0] // 2))
    label: object = shot.get("label")
    if label:
        plate = fx.over(plate, pill_rgba(str(label)), (W // 2 - pill_rgba(str(label)).shape[1] // 2, 34))
    return plate


def render_shot(shot: dict[str, object], local: int, frames: int, art: dict[str, np.ndarray]) -> np.ndarray:
    """Picture of one shot at a local frame, copy included."""
    card: object = shot.get("card")
    if card == "number":
        plate: np.ndarray = number_card(shot, local, frames)
    elif card == "title":
        plate = title_card(shot, local, frames, art)
    else:
        plate = footage(shot, local, frames)
    return with_copy(plate, shot, local / FPS)


def load_art(path: str) -> dict[str, np.ndarray]:
    """Premultiplied wordmark raster."""
    img: Image.Image = Image.open(path).convert("RGBA")
    arr: np.ndarray = np.asarray(img).astype(np.float32)
    arr[..., :3] *= arr[..., 3:4] / 255.0
    return {"wordmark": arr.astype(np.uint8)}


def main() -> None:
    """Render every frame, pipe to FFmpeg, then mux the mastered score."""
    assert ARGS is not None
    edit: dict[str, object] = json.loads(ARGS.edit.read_text(encoding="utf-8"))
    out: Path = ARGS.out
    shots: list[dict[str, object]] = edit["shots"]
    art: dict[str, np.ndarray] = load_art(str(edit["wordmark"]))
    silent: Path = out.with_suffix(".silent.mp4")
    encoder = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-colorspace",
            "bt709",
            str(silent),
        ],
        stdin=subprocess.PIPE,
    )
    assert encoder.stdin is not None
    total: int = 0
    for i, shot in enumerate(shots):
        frames: int = round(float(str(shot["seconds"])) * FPS)
        nxt: dict[str, object] | None = shots[i + 1] if i + 1 < len(shots) else None
        kind: str = str(shot.get("out", "cut"))
        span: int = int(str(shot.get("out_frames", 14)))
        for local in range(frames):
            plate: np.ndarray = render_shot(shot, local, frames, art)
            tail: int = local - (frames - span)
            if nxt is not None and kind != "cut" and tail >= 0:
                incoming: np.ndarray = render_shot(nxt, 0, round(float(str(nxt["seconds"])) * FPS), art)
                u: float = (tail + 1) / span
                if kind == "coarse":
                    plate = fx.coarse_cut(plate, incoming, u, origin=(W // 2, H // 2), cell=48, peak=0.45)
                elif kind == "bands":
                    plate = fx.bands(
                        plate, incoming, u, cuts=[270, 540, 810], order=[0.3, 0, 0.45, 0.15], lag=0.4, blur=24
                    )
            encoder.stdin.write(np.ascontiguousarray(plate).tobytes())
            total += 1
        print(f"shot {i + 1}/{len(shots)} {shot.get('name', '')}: {frames} frames", flush=True)
    encoder.stdin.close()
    encoder.wait()
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(silent),
            "-i",
            str(edit["score"]),
            "-af",
            "loudnorm=I=-15:TP=-1.5:LRA=11",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-ar",
            "48000",
            "-shortest",
            "-movflags",
            "+faststart",
            str(out),
        ],
        check=True,
    )
    print(f"{out}: {total} frames, {total / FPS:.2f}s, {math.ceil(out.stat().st_size / 1e6)} MB")


if __name__ == "__main__":
    main()
