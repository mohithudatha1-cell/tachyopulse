"""Unit tests for profiler.convert using SYNTHETIC fixtures and optional real day9-raw.jsonl."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from profiler.convert import convert_folded, convert_jsonl, convert_raw
from profiler.schema import SCHEMA_VERSION, Frame, SchemaValidationError, load_capture, save_capture

_REAL_DAY9_JSONL = Path("benchmarks") / "results" / "day9-raw.jsonl"


@pytest.fixture
def synthetic_raw_jsonl(tmp_path: Path) -> Path:
    """SYNTHETIC Tachyon JsonlCollector output fixture."""
    path = tmp_path / "synthetic-raw.jsonl"
    lines = [
        {"type": "meta", "v": 0, "run_id": "synthetic-run", "sample_interval_usec": 10000},
        {
            "type": "string_table",
            "v": 0,
            "run_id": "synthetic-run",
            "strings": [
                {"str_id": 0, "value": "app/main.py"},
                {"str_id": 1, "value": "burn"},
                {"str_id": 2, "value": "idle"},
            ],
        },
        {
            "type": "frame_table",
            "v": 0,
            "run_id": "synthetic-run",
            "frames": [
                {"frame_id": 0, "path_str_id": 0, "func_str_id": 1, "line": 42},
                {"frame_id": 1, "path_str_id": 0, "func_str_id": 2, "line": 10},
            ],
        },
        {
            "type": "agg",
            "v": 0,
            "run_id": "synthetic-run",
            "kind": "frame",
            "scope": "final",
            "samples_total": 7,
            "entries": [
                {"frame_id": 0, "self": 7, "cumulative": 7},
                {"frame_id": 1, "self": 0, "cumulative": 7},
            ],
        },
        {"type": "end", "v": 0, "run_id": "synthetic-run", "samples_total": 7},
    ]
    path.write_text("\n".join(json.dumps(item) for item in lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def synthetic_raw_folded(tmp_path: Path) -> Path:
    """SYNTHETIC Tachyon CollapsedStackCollector (.folded) output fixture."""
    path = tmp_path / "synthetic-raw.folded"
    path.write_text(
        "tid:23048;main.py:run:10;work.py:burn:42 12\n"
        "C:\\app\\main.py:idle:5 3\n",
        encoding="utf-8",
    )
    return path


def test_convert_jsonl_synthetic(synthetic_raw_jsonl: Path) -> None:
    """Verify SYNTHETIC JsonlCollector output converts to normalized Capture."""
    capture = convert_raw(synthetic_raw_jsonl, pid=999, duration_s=1.0)
    assert capture.schema_version == SCHEMA_VERSION
    assert capture.rate_hz == 100
    assert capture.pid == 999
    assert len(capture.samples) == 1
    sample = capture.samples[0]
    assert sample.weight == 7
    assert sample.timestamp is None
    assert sample.thread_id is None
    assert sample.frames == (Frame(file="app/main.py", function="burn", line=42),)


def test_convert_folded_synthetic(synthetic_raw_folded: Path) -> None:
    """Verify SYNTHETIC .folded output converts with root-to-leaf frames and optional tid."""
    capture = convert_raw(synthetic_raw_folded, rate_hz=100)
    assert capture.schema_version == SCHEMA_VERSION
    assert capture.rate_hz == 100
    assert len(capture.samples) == 2

    first = capture.samples[0]
    assert first.thread_id == 23048
    assert first.weight == 12
    assert first.timestamp is None
    assert first.frames == (
        Frame(file="main.py", function="run", line=10),
        Frame(file="work.py", function="burn", line=42),
    )

    second = capture.samples[1]
    assert second.thread_id is None
    assert second.weight == 3
    assert second.frames == (Frame(file="C:\\app\\main.py", function="idle", line=5),)


def test_convert_empty_folded_synthetic(tmp_path: Path) -> None:
    """Verify SYNTHETIC empty .folded file converts to an empty Capture."""
    empty_folded = tmp_path / "empty.folded"
    empty_folded.write_text("", encoding="utf-8")
    capture = convert_folded(empty_folded)
    assert capture.samples == ()


def test_convert_errors_synthetic(tmp_path: Path) -> None:
    """Verify clear errors on malformed SYNTHETIC inputs and unsupported extensions."""
    bad_ext = tmp_path / "data.txt"
    bad_ext.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported raw profiler format"):
        convert_raw(bad_ext)

    no_meta = tmp_path / "no-meta.jsonl"
    no_meta.write_text(json.dumps({"type": "end", "samples_total": 0}) + "\n", encoding="utf-8")
    with pytest.raises(SchemaValidationError, match="missing a 'meta' record"):
        convert_jsonl(no_meta)


@pytest.mark.skipif(
    not _REAL_DAY9_JSONL.exists(),
    reason="Real capture benchmarks/results/day9-raw.jsonl not present locally",
)
def test_convert_real_day9_raw_jsonl_round_trip(tmp_path: Path) -> None:
    """Convert the real benchmarks/results/day9-raw.jsonl if present and verify round-trip."""
    capture = convert_jsonl(_REAL_DAY9_JSONL)
    assert capture.schema_version == SCHEMA_VERSION
    assert capture.rate_hz == 100
    assert len(capture.samples) > 0
    assert all(sample.timestamp is None for sample in capture.samples)
    assert all(sample.thread_id is None for sample in capture.samples)

    out_path = tmp_path / "day9-normalized.jsonl"
    save_capture(out_path, capture)
    reloaded = load_capture(out_path)
    assert reloaded == capture
    assert len(reloaded.samples) == len(capture.samples)
    assert reloaded.samples[0].frames == capture.samples[0].frames
