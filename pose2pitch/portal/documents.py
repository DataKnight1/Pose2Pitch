"""Indexed, individually compressed read-only documents for Pose2Pitch."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import struct
import tempfile
from pathlib import Path
from typing import Any


def encode(value: Any) -> bytes:
    """Encode an existing JSON response without NaN or lossy rounding."""
    return json.dumps(value, separators=(",", ":"), allow_nan=False, default=str).encode()


class Archive:
    """Write large archives sequentially, replacing the destination only on success."""

    def __init__(self, path: Path, match_id: int, kind: str, profile: str) -> None:
        """Reserve metadata only. The temporary file opens on context entry."""
        self.path = path
        self.records: dict[str, list[Any]] = {}
        self.index = dict(version=1, kind=kind, match_id=match_id, profile=profile, records=self.records)

    def __enter__(self) -> Archive:
        """Create the private staging file alongside the destination."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = tempfile.NamedTemporaryFile(dir=self.path.parent, suffix=".p2p.part", delete=False)
        self.stream.write(b"P2PFILE1")
        return self

    def add(self, key: str, value: Any) -> None:
        """Write one API response as a separately readable gzip member."""
        self.compressed(key, gzip.compress(encode(value), compresslevel=1, mtime=0))

    def compressed(self, key: str, blob: bytes) -> None:
        """Index an already compressed response."""
        size = int.from_bytes(blob[-4:], "little")
        if key in self.records or not 0 < size <= 64 * 1024**2:
            raise ValueError(f"Duplicate or oversized document: {key}")
        self.records[key] = [self.stream.tell(), len(blob), size, hashlib.sha256(blob).hexdigest()]
        self.stream.write(blob)

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        """Append a bounded footer and publish atomically."""
        temp = Path(self.stream.name)
        try:
            with self.stream:
                if exc_type is None:
                    index = encode(self.index)
                    if len(index) > 16 * 1024**2:
                        raise ValueError("Package index too large")
                    self.stream.write(index + struct.pack("<I", len(index)) + b"P2PINDEX")
            if exc_type is None:
                os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)
