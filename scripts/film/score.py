"""Original synthesized score for the Pose2Pitch film (no samples, no third-party recordings).

A 112 BPM pulse in A minor: a soft pad progression, a muted kick and ticking hats, rising swells into
the cue times and a resolving final chord with a natural decay. Writes a 48 kHz stereo WAV.

    python score.py cues.json score.wav
"""

from __future__ import annotations

import argparse
import json
import wave
from pathlib import Path

import numpy as np

RATE: int = 48_000
BPM: float = 112.0
BEAT: float = 60.0 / BPM


def midi(note: float) -> float:
    """Frequency in hertz of a MIDI note number."""
    return 440.0 * 2.0 ** ((note - 69.0) / 12.0)


def envelope(n: int, attack: float, release: float) -> np.ndarray:
    """Linear attack and exponential-like release over n samples."""
    t: np.ndarray = np.arange(n) / RATE
    rise: np.ndarray = np.clip(t / max(attack, 1e-4), 0.0, 1.0)
    fall: np.ndarray = np.clip((n / RATE - t) / max(release, 1e-4), 0.0, 1.0)
    return rise * fall**1.5


def pad(notes: list[float], seconds: float, level: float) -> np.ndarray:
    """Detuned saw-like chord, low-passed by averaging harmonics, stereo-spread."""
    n: int = int(seconds * RATE)
    t: np.ndarray = np.arange(n) / RATE
    out: np.ndarray = np.zeros((n, 2))
    for i, note in enumerate(notes):
        for detune, side in ((-0.07, 0), (0.07, 1)):
            f: float = midi(note + detune)
            wave_: np.ndarray = sum(np.sin(2 * np.pi * f * k * t) / k**1.6 for k in range(1, 7))
            out[:, side] += wave_ * (0.9 if i == 0 else 0.6)
    return out * envelope(n, 0.6, 1.2)[:, None] * level / max(len(notes), 1)


def kick(level: float) -> np.ndarray:
    """Short pitched-down sine thump."""
    n: int = int(0.32 * RATE)
    t: np.ndarray = np.arange(n) / RATE
    freq: np.ndarray = 46 + 90 * np.exp(-t * 28)
    body: np.ndarray = np.sin(2 * np.pi * np.cumsum(freq) / RATE) * np.exp(-t * 9)
    return np.repeat((body * level)[:, None], 2, axis=1)


def tick(level: float, rng: np.random.Generator) -> np.ndarray:
    """Filtered noise hat."""
    n: int = int(0.05 * RATE)
    noise: np.ndarray = rng.standard_normal(n)
    noise = noise - np.convolve(noise, np.ones(6) / 6, mode="same")
    shaped: np.ndarray = noise * np.exp(-np.arange(n) / RATE * 90) * level
    return np.stack([shaped * 0.8, shaped], axis=1)


def swell(seconds: float, level: float, rng: np.random.Generator) -> np.ndarray:
    """Rising filtered noise into a cue."""
    n: int = int(seconds * RATE)
    noise: np.ndarray = rng.standard_normal((n, 2))
    smooth: np.ndarray = np.stack([np.convolve(noise[:, c], np.ones(24) / 24, mode="same") for c in range(2)], axis=1)
    ramp: np.ndarray = (np.arange(n) / n) ** 2.4
    return smooth * ramp[:, None] * level


def hit(level: float) -> np.ndarray:
    """Low sub boom with a bright transient for a cue landing."""
    n: int = int(1.4 * RATE)
    t: np.ndarray = np.arange(n) / RATE
    sub: np.ndarray = np.sin(2 * np.pi * 55 * t) * np.exp(-t * 3.2)
    bright: np.ndarray = np.sin(2 * np.pi * midi(81) * t) * np.exp(-t * 14) * 0.25
    mono: np.ndarray = (sub + bright) * level
    return np.stack([mono, mono], axis=1)


def place(track: np.ndarray, clip: np.ndarray, at: float) -> None:
    """Mix clip into track starting at `at` seconds, truncating at the end."""
    start: int = int(at * RATE)
    if start >= len(track):
        return
    end: int = min(len(track), start + len(clip))
    track[start:end] += clip[: end - start]


def main() -> None:
    """Render the score for the duration and cue times in cues.json."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cues", type=Path, help="cue list (cues.json)")
    parser.add_argument("out", type=Path, help="output WAV")
    args: argparse.Namespace = parser.parse_args()
    cues: dict[str, object] = json.loads(args.cues.read_text(encoding="utf-8"))
    duration: float = float(str(cues["duration"]))
    hits: list[float] = [float(x) for x in cues["hits"]]  # type-checked list of cue seconds
    pulse_from: float = float(str(cues.get("pulse_from", 2.6)))
    pulse_to: float = float(str(cues.get("pulse_to", duration - 4.5)))
    rng: np.random.Generator = np.random.default_rng(20261218)
    track: np.ndarray = np.zeros((int((duration + 0.2) * RATE), 2))
    progression: list[list[float]] = [[57, 60, 64, 69], [53, 57, 60, 65], [48, 55, 60, 64], [55, 59, 62, 67]]
    bar: float = 4 * BEAT
    at: float = 0.0
    index: int = 0
    while at < duration - 4.0:
        place(track, pad(progression[index % 4], bar + 1.2, 0.22), at)
        at += bar
        index += 1
    beat_time: float = pulse_from
    count: int = 0
    while beat_time < pulse_to:
        place(track, kick(0.55 if count % 4 == 0 else 0.32), beat_time)
        place(track, tick(0.10, rng), beat_time + BEAT / 2)
        beat_time += BEAT
        count += 1
    for cue in hits:
        place(track, swell(0.9, 0.12, rng), max(0.0, cue - 0.9))
        place(track, hit(0.5), cue)
    place(track, pad([45, 57, 60, 64, 69], 4.8, 0.32), duration - 4.6)
    place(track, hit(0.42), duration - 4.6)
    fade: int = int(0.6 * RATE)
    track[-fade:] *= np.linspace(1.0, 0.0, fade)[:, None]
    track /= max(np.max(np.abs(track)), 1e-9) / 0.89
    pcm: np.ndarray = (track * 32767).astype("<i2")
    with wave.open(str(args.out), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(pcm.tobytes())
    print(f"score {duration:.2f}s -> {args.out}")


if __name__ == "__main__":
    main()
