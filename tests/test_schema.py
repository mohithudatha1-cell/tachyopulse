"""Unit tests for profiler.schema using SYNTHETIC fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from profiler.schema import (
    SCHEMA_VERSION,
    Capture,
    Frame,
    Sample,
    SchemaValidationError,
    load_capture,
    save_capture,
)


@pytest.fixture
def synthetic_capture() -> Capture:
    """SYNTHETIC capture fixture for schema serialization and round-trip tests."""
    return Capture(
        schema_version=SCHEMA_VERSION,
        python_version="3.15.3",
        pid=4242,
        rate_hz=100,
        duration_s=3.0,
        async_aware=False,
        start_time="2026-12-18T04:00:00Z",
        samples=[
            Sample(
                timestamp=0.01,
                pid=4242,
                thread_id=101,
                frames=[
                    Frame(file="app/main.py", function="main", line=10),
                    Frame(file="app/work.py", function="burn", line=42),
                ],
                weight=5,
            ),
            Sample(
                timestamp=None,
                pid=4242,
                thread_id=None,
                frames=[Frame(file="__init__", function="__init__", line=-1)],
                weight=1,
            ),
        ],
    )


def test_save_and_load_round_trip_synthetic(tmp_path: Path, synthetic_capture: Capture) -> None:
    """Verify SYNTHETIC capture round-trips cleanly through save_capture/load_capture."""
    out_path = tmp_path / "nested" / "capture.jsonl"
    saved = save_capture(out_path, synthetic_capture)
    assert saved == out_path

    raw_lines = out_path.read_text(encoding="utf-8").splitlines()
    assert len(raw_lines) == 3
    assert json.loads(raw_lines[0])["type"] == "header"
    assert json.loads(raw_lines[1])["type"] == "sample"

    loaded = load_capture(out_path)
    assert loaded == synthetic_capture


def test_empty_capture_round_trip_synthetic(tmp_path: Path) -> None:
    """Verify SYNTHETIC empty capture (0 samples) round-trips with header only."""
    empty_capture = Capture(
        schema_version=SCHEMA_VERSION,
        pid=1234,
        rate_hz=50,
        duration_s=1.0,
        samples=(),
    )
    out_path = tmp_path / "empty.jsonl"
    save_capture(out_path, empty_capture)

    raw_lines = out_path.read_text(encoding="utf-8").splitlines()
    assert len(raw_lines) == 1

    loaded = load_capture(out_path)
    assert loaded == empty_capture
    assert loaded.samples == ()


def test_rejects_unknown_schema_version_synthetic(tmp_path: Path) -> None:
    """Verify unknown schema_version is rejected both in Capture and load_capture."""
    with pytest.raises(SchemaValidationError, match="Unsupported schema_version"):
        Capture(schema_version="99.0")

    bad_file = tmp_path / "bad-version.jsonl"
    bad_file.write_text(
        json.dumps({"type": "header", "schema_version": "2.0"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(SchemaValidationError, match="Unsupported schema_version"):
        load_capture(bad_file)


def test_validation_errors_synthetic(tmp_path: Path) -> None:
    """Verify clear SchemaValidationError messages for invalid SYNTHETIC inputs."""
    with pytest.raises(SchemaValidationError, match="Frame.file"):
        Frame(file="", function="fn", line=1)

    with pytest.raises(SchemaValidationError, match="Frame.line"):
        Frame(file="a.py", function="fn", line=-2)

    with pytest.raises(SchemaValidationError, match="Sample.frames"):
        Sample(frames=())

    with pytest.raises(SchemaValidationError, match="Sample.weight"):
        Sample(frames=[Frame(file="a.py", function="fn", line=1)], weight=0)

    with pytest.raises(SchemaValidationError, match="Capture.rate_hz"):
        Capture(rate_hz=0)

    with pytest.raises(SchemaValidationError, match="Capture.start_time"):
        Capture(start_time="not-a-timestamp")

    empty_file = tmp_path / "empty-file.jsonl"
    empty_file.write_text("", encoding="utf-8")
    with pytest.raises(SchemaValidationError, match="empty"):
        load_capture(empty_file)


def test_loads_v1_0_schema_backward_compat_synthetic(tmp_path: Path) -> None:
    """Verify SYNTHETIC schema_version 1.0 file without task_id/is_async loads cleanly."""
    v1_0_file = tmp_path / "v1_0.jsonl"
    v1_0_file.write_text(
        json.dumps({"type": "header", "schema_version": "1.0", "pid": 100}) + "\n"
        + json.dumps(
            {
                "type": "sample",
                "timestamp": None,
                "pid": 100,
                "thread_id": 1,
                "frames": [{"file": "a.py", "function": "f", "line": 1}],
                "weight": 2,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    loaded = load_capture(v1_0_file)
    assert loaded.schema_version == "1.0"
    assert len(loaded.samples) == 1
    assert loaded.samples[0].task_id is None
    assert loaded.samples[0].is_async is False
