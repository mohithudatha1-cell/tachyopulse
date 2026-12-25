"""Converters from raw Tachyon collector outputs (.jsonl, .folded) to Capture."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from profiler.schema import SCHEMA_VERSION, Capture, Frame, Sample, SchemaValidationError


def _parse_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SchemaValidationError(f"Expected integer for {field}, got {value!r}")
    return value


def convert_jsonl(
    path: str | Path,
    *,
    pid: int | None = None,
    duration_s: float | None = None,
    async_aware: bool = False,
    start_time: str | None = None,
    python_version: str | None = None,
) -> Capture:
    """Convert Python 3.15 Tachyon JsonlCollector output into a normalized Capture."""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"Raw JSONL file does not exist: {source}")

    meta: dict[str, Any] | None = None
    strings: dict[int, str] = {}
    frames: dict[int, Frame] = {}
    samples: list[Sample] = []

    with source.open("r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise SchemaValidationError(f"Invalid JSON on line {line_no} of {source}: {exc}") from exc

            if not isinstance(record, dict):
                raise SchemaValidationError(f"Line {line_no} of {source} must be a JSON object")

            rec_type = record.get("type")
            if rec_type == "meta":
                meta = record
            elif rec_type == "string_table":
                for entry in record.get("strings", []):
                    str_id = _parse_int(entry.get("str_id"), "string_table.str_id")
                    val = entry.get("value")
                    if not isinstance(val, str):
                        raise SchemaValidationError(f"string_table[{str_id}].value must be a string")
                    strings[str_id] = val
            elif rec_type == "frame_table":
                for entry in record.get("frames", []):
                    frame_id = _parse_int(entry.get("frame_id"), "frame_table.frame_id")
                    path_str_id = _parse_int(entry.get("path_str_id"), "frame_table.path_str_id")
                    func_str_id = _parse_int(entry.get("func_str_id"), "frame_table.func_str_id")
                    line = _parse_int(entry.get("line"), "frame_table.line")
                    if path_str_id not in strings:
                        raise SchemaValidationError(f"Unknown path_str_id {path_str_id} in frame {frame_id}")
                    if func_str_id not in strings:
                        raise SchemaValidationError(f"Unknown func_str_id {func_str_id} in frame {frame_id}")
                    frames[frame_id] = Frame(
                        file=strings[path_str_id],
                        function=strings[func_str_id],
                        line=line,
                    )
            elif rec_type == "agg":
                for entry in record.get("entries", []):
                    frame_id = _parse_int(entry.get("frame_id"), "agg.frame_id")
                    self_count = _parse_int(entry.get("self"), "agg.self")
                    if self_count <= 0:
                        continue
                    if frame_id not in frames:
                        raise SchemaValidationError(f"Unknown frame_id {frame_id} in agg entries")
                    samples.append(
                        Sample(
                            frames=(frames[frame_id],),
                            weight=self_count,
                            timestamp=None,
                            pid=pid,
                            thread_id=None,
                        )
                    )
            elif rec_type == "end":
                continue

    if meta is None:
        raise SchemaValidationError(f"Raw JSONL file {source} is missing a 'meta' record")

    interval_usec = meta.get("sample_interval_usec")
    rate_hz: int | None = None
    if interval_usec is not None:
        interval_int = _parse_int(interval_usec, "meta.sample_interval_usec")
        if interval_int <= 0:
            raise SchemaValidationError(f"meta.sample_interval_usec must be positive, got {interval_int}")
        rate_hz = max(1, round(1_000_000 / interval_int))

    return Capture(
        schema_version=SCHEMA_VERSION,
        python_version=python_version,
        pid=pid,
        rate_hz=rate_hz,
        duration_s=duration_s,
        async_aware=async_aware,
        start_time=start_time,
        samples=samples,
    )


def convert_folded(
    path: str | Path,
    *,
    pid: int | None = None,
    rate_hz: int | None = None,
    duration_s: float | None = None,
    async_aware: bool = False,
    start_time: str | None = None,
    python_version: str | None = None,
) -> Capture:
    """Convert CollapsedStackCollector (.folded) output into a normalized Capture."""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"Folded stack file does not exist: {source}")

    samples: list[Sample] = []
    with source.open("r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            parts = stripped.rsplit(None, 1)
            if len(parts) != 2:
                raise SchemaValidationError(
                    f"Malformed folded stack on line {line_no} of {source}: expected '<stack> <count>'"
                )
            stack_str, count_str = parts
            try:
                weight = int(count_str)
            except ValueError as exc:
                raise SchemaValidationError(
                    f"Invalid sample weight {count_str!r} on line {line_no} of {source}"
                ) from exc

            tokens = stack_str.split(";")
            thread_id: int | None = None
            if tokens and tokens[0].startswith("tid:"):
                raw_tid = tokens[0][4:]
                try:
                    thread_id = int(raw_tid)
                except ValueError as exc:
                    raise SchemaValidationError(
                        f"Invalid thread id {raw_tid!r} on line {line_no} of {source}"
                    ) from exc
                tokens = tokens[1:]

            task_id: str | None = None
            is_async = False
            if tokens and tokens[0].startswith("<task>:") and len(tokens) > 1:
                task_parts = tokens[0].split(":", 2)
                if len(task_parts) >= 2 and task_parts[1]:
                    task_id = task_parts[1]
                    is_async = True
                    tokens = tokens[1:]

            if not tokens:
                raise SchemaValidationError(f"No stack frames found on line {line_no} of {source}")

            parsed_frames: list[Frame] = []
            for token in tokens:
                frame_parts = token.rsplit(":", 2)
                if len(frame_parts) != 3:
                    raise SchemaValidationError(
                        f"Malformed frame {token!r} on line {line_no} of {source}: expected 'file:function:line'"
                    )
                file_name, func_name, line_str = frame_parts
                try:
                    line_num = int(line_str)
                except ValueError as exc:
                    raise SchemaValidationError(
                        f"Invalid line number {line_str!r} in frame {token!r} on line {line_no}"
                    ) from exc
                parsed_frames.append(Frame(file=file_name, function=func_name, line=line_num))

            samples.append(
                Sample(
                    frames=parsed_frames,
                    weight=weight,
                    timestamp=None,
                    pid=pid,
                    thread_id=thread_id,
                    task_id=task_id,
                    is_async=is_async,
                )
            )

    return Capture(
        schema_version=SCHEMA_VERSION,
        python_version=python_version,
        pid=pid,
        rate_hz=rate_hz,
        duration_s=duration_s,
        async_aware=async_aware,
        start_time=start_time,
        samples=samples,
    )


def convert_raw(
    path: str | Path,
    *,
    pid: int | None = None,
    rate_hz: int | None = None,
    duration_s: float | None = None,
    async_aware: bool = False,
    start_time: str | None = None,
    python_version: str | None = None,
) -> Capture:
    """Convert a raw .jsonl or .folded file into a normalized Capture based on file suffix."""
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix == ".jsonl":
        return convert_jsonl(
            source,
            pid=pid,
            duration_s=duration_s,
            async_aware=async_aware,
            start_time=start_time,
            python_version=python_version,
        )
    if suffix == ".folded":
        return convert_folded(
            source,
            pid=pid,
            rate_hz=rate_hz,
            duration_s=duration_s,
            async_aware=async_aware,
            start_time=start_time,
            python_version=python_version,
        )
    raise ValueError(f"Unsupported raw profiler format {source.suffix!r}; expected .jsonl or .folded")
