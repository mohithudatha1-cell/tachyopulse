"""Normalized profiling sample schema and JSONL serialization."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = "1.1"
SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.0", SCHEMA_VERSION})


class SchemaValidationError(ValueError):
    """Raised when a profiling capture, sample, or frame fails schema validation."""


def _is_real_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_real_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@dataclass(frozen=True)
class Frame:
    """Single stack frame within a profiling sample."""

    file: str
    function: str
    line: int

    def __post_init__(self) -> None:
        if not isinstance(self.file, str) or not self.file:
            raise SchemaValidationError(f"Frame.file must be a non-empty string, got {self.file!r}")
        if not isinstance(self.function, str) or not self.function:
            raise SchemaValidationError(f"Frame.function must be a non-empty string, got {self.function!r}")
        if not _is_real_int(self.line) or self.line < -1:
            raise SchemaValidationError(f"Frame.line must be an integer >= -1, got {self.line!r}")

    def to_dict(self) -> dict[str, Any]:
        """Serialize frame to a JSON-compatible dictionary."""
        return {
            "file": self.file,
            "function": self.function,
            "line": self.line,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Frame:
        """Deserialize and validate a Frame from a dictionary."""
        if not isinstance(data, dict):
            raise SchemaValidationError(f"Frame entry must be an object, got {type(data).__name__}")
        for key in ("file", "function", "line"):
            if key not in data:
                raise SchemaValidationError(f"Frame missing required field {key!r}")
        return cls(
            file=data["file"],
            function=data["function"],
            line=data["line"],
        )


@dataclass(frozen=True)
class Sample:
    """Normalized stack sample ordered root-to-leaf with occurrence weight."""

    frames: tuple[Frame, ...] | Iterable[Frame]
    weight: int = 1
    timestamp: float | None = None
    pid: int | None = None
    thread_id: int | None = None
    task_id: str | None = None
    is_async: bool = False

    def __post_init__(self) -> None:
        frames_tuple = tuple(self.frames)
        if not frames_tuple:
            raise SchemaValidationError("Sample.frames must contain at least one Frame")
        for idx, frame in enumerate(frames_tuple):
            if not isinstance(frame, Frame):
                raise SchemaValidationError(
                    f"Sample.frames[{idx}] must be a Frame, got {type(frame).__name__}"
                )
        object.__setattr__(self, "frames", frames_tuple)

        if not _is_real_int(self.weight) or self.weight < 1:
            raise SchemaValidationError(f"Sample.weight must be an integer >= 1, got {self.weight!r}")

        if self.timestamp is not None:
            if not _is_real_number(self.timestamp) or not math.isfinite(self.timestamp) or self.timestamp < 0:
                raise SchemaValidationError(
                    f"Sample.timestamp must be a finite number >= 0 or None, got {self.timestamp!r}"
                )
            object.__setattr__(self, "timestamp", float(self.timestamp))

        if self.pid is not None and (not _is_real_int(self.pid) or self.pid <= 0):
            raise SchemaValidationError(f"Sample.pid must be a positive integer or None, got {self.pid!r}")

        if self.thread_id is not None and (not _is_real_int(self.thread_id) or self.thread_id < 0):
            raise SchemaValidationError(
                f"Sample.thread_id must be a non-negative integer or None, got {self.thread_id!r}"
            )

        if self.task_id is not None and (not isinstance(self.task_id, str) or not self.task_id.strip()):
            raise SchemaValidationError(
                f"Sample.task_id must be a non-empty string or None, got {self.task_id!r}"
            )

        if not isinstance(self.is_async, bool):
            raise SchemaValidationError(
                f"Sample.is_async must be a boolean, got {self.is_async!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialize sample to a JSON-compatible dictionary."""
        return {
            "type": "sample",
            "timestamp": self.timestamp,
            "pid": self.pid,
            "thread_id": self.thread_id,
            "task_id": self.task_id,
            "is_async": self.is_async,
            "frames": [frame.to_dict() for frame in self.frames],
            "weight": self.weight,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Sample:
        """Deserialize and validate a Sample from a dictionary."""
        if not isinstance(data, dict):
            raise SchemaValidationError(f"Sample record must be an object, got {type(data).__name__}")
        if "frames" not in data or not isinstance(data["frames"], list):
            raise SchemaValidationError("Sample record must contain a 'frames' list")
        if "weight" not in data:
            raise SchemaValidationError("Sample record missing required field 'weight'")
        frames = tuple(Frame.from_dict(item) for item in data["frames"])
        return cls(
            frames=frames,
            weight=data["weight"],
            timestamp=data.get("timestamp"),
            pid=data.get("pid"),
            thread_id=data.get("thread_id"),
            task_id=data.get("task_id"),
            is_async=data.get("is_async", False),
        )


@dataclass(frozen=True)
class Capture:
    """Normalized profiling capture header and ordered samples."""

    schema_version: str = SCHEMA_VERSION
    python_version: str | None = None
    pid: int | None = None
    rate_hz: int | None = None
    duration_s: float | None = None
    async_aware: bool = False
    start_time: str | None = None
    samples: tuple[Sample, ...] | Iterable[Sample] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.schema_version, str) or self.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
            raise SchemaValidationError(
                f"Unsupported schema_version {self.schema_version!r}; "
                f"supported versions: {sorted(SUPPORTED_SCHEMA_VERSIONS)}"
            )

        if self.python_version is not None and (
            not isinstance(self.python_version, str) or not self.python_version.strip()
        ):
            raise SchemaValidationError(
                f"Capture.python_version must be a non-empty string or None, got {self.python_version!r}"
            )

        if self.pid is not None and (not _is_real_int(self.pid) or self.pid <= 0):
            raise SchemaValidationError(f"Capture.pid must be a positive integer or None, got {self.pid!r}")

        if self.rate_hz is not None and (not _is_real_int(self.rate_hz) or self.rate_hz <= 0):
            raise SchemaValidationError(f"Capture.rate_hz must be a positive integer or None, got {self.rate_hz!r}")

        if self.duration_s is not None:
            if not _is_real_number(self.duration_s) or not math.isfinite(self.duration_s) or self.duration_s < 0:
                raise SchemaValidationError(
                    f"Capture.duration_s must be a finite number >= 0 or None, got {self.duration_s!r}"
                )
            object.__setattr__(self, "duration_s", float(self.duration_s))

        if not isinstance(self.async_aware, bool):
            raise SchemaValidationError(
                f"Capture.async_aware must be a boolean, got {self.async_aware!r}"
            )

        if self.start_time is not None:
            if not isinstance(self.start_time, str) or not self.start_time.strip():
                raise SchemaValidationError(
                    f"Capture.start_time must be an ISO-8601 string or None, got {self.start_time!r}"
                )
            try:
                datetime.fromisoformat(self.start_time.replace("Z", "+00:00"))
            except ValueError as exc:
                raise SchemaValidationError(
                    f"Capture.start_time must be a valid ISO-8601 timestamp, got {self.start_time!r}"
                ) from exc

        samples_tuple = tuple(self.samples)
        for idx, sample in enumerate(samples_tuple):
            if not isinstance(sample, Sample):
                raise SchemaValidationError(
                    f"Capture.samples[{idx}] must be a Sample, got {type(sample).__name__}"
                )
        object.__setattr__(self, "samples", samples_tuple)

    def header_dict(self) -> dict[str, Any]:
        """Serialize capture metadata as the JSONL header line."""
        return {
            "type": "header",
            "schema_version": self.schema_version,
            "python_version": self.python_version,
            "pid": self.pid,
            "rate_hz": self.rate_hz,
            "duration_s": self.duration_s,
            "async_aware": self.async_aware,
            "start_time": self.start_time,
        }


def save_capture(path: str | Path, capture: Capture) -> Path:
    """Write a normalized Capture to JSON Lines (header line first, then one sample per line)."""
    if not isinstance(capture, Capture):
        raise SchemaValidationError(f"capture must be a Capture instance, got {type(capture).__name__}")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(capture.header_dict(), separators=(",", ":")) + "\n")
        for sample in capture.samples:
            fh.write(json.dumps(sample.to_dict(), separators=(",", ":")) + "\n")
    return target


def load_capture(path: str | Path) -> Capture:
    """Load and validate a normalized Capture from a JSON Lines file."""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"Capture file does not exist: {source}")

    with source.open("r", encoding="utf-8") as fh:
        lines = [line.rstrip("\r\n") for line in fh if line.strip()]

    if not lines:
        raise SchemaValidationError(f"Capture file is empty: {source}")

    try:
        header = json.loads(lines[0])
    except json.JSONDecodeError as exc:
        raise SchemaValidationError(f"Invalid JSON in header line 1: {exc}") from exc

    if not isinstance(header, dict) or header.get("type") != "header":
        raise SchemaValidationError("Line 1 must be a JSON object with type='header'")

    if "schema_version" not in header:
        raise SchemaValidationError("Header missing required field 'schema_version'")

    samples: list[Sample] = []
    for line_no, raw_line in enumerate(lines[1:], start=2):
        try:
            record = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise SchemaValidationError(f"Invalid JSON on sample line {line_no}: {exc}") from exc
        if not isinstance(record, dict) or record.get("type") != "sample":
            raise SchemaValidationError(f"Line {line_no} must be a JSON object with type='sample'")
        try:
            samples.append(Sample.from_dict(record))
        except SchemaValidationError as exc:
            raise SchemaValidationError(f"Invalid sample on line {line_no}: {exc}") from exc

    return Capture(
        schema_version=header["schema_version"],
        python_version=header.get("python_version"),
        pid=header.get("pid"),
        rate_hz=header.get("rate_hz"),
        duration_s=header.get("duration_s"),
        async_aware=header.get("async_aware", False),
        start_time=header.get("start_time"),
        samples=samples,
    )
