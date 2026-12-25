"""Tests for sys.monitoring-based event-loop blocker detection."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from profiler.blocker import (
    BlockerDetector,
    BlockerEvent,
    read_blocker_events,
)

BASE_URL = "http://127.0.0.1:8000"


def _start_target_app() -> tuple[subprocess.Popen[str], int]:
    """Start target_app as a subprocess and return (process, real_python_pid)."""
    proc = subprocess.Popen(
        [sys.executable, "-m", "target_app.run"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    startup_line = proc.stdout.readline().strip()
    match = re.search(r"PID:\s*(\d+)", startup_line)
    real_pid = int(match.group(1)) if match else proc.pid

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{BASE_URL}/health", timeout=0.5) as resp:
                if resp.status == 200:
                    return proc, real_pid
        except Exception:
            time.sleep(0.1)

    proc.terminate()
    proc.wait(timeout=5)
    raise RuntimeError(f"target_app failed to start (startup line: {startup_line!r})")


def _stop_target_app(proc: subprocess.Popen[str]) -> None:
    """Terminate target_app subprocess cleanly."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def _http_get(path: str, timeout: float = 5.0) -> str:
    with urllib.request.urlopen(f"{BASE_URL}{path}", timeout=timeout) as resp:
        assert resp.status == 200
        return resp.read().decode("utf-8")


def _inject_detector(pid: int, threshold_ms: float, output_path: Path) -> None:
    """Run the profiler CLI in --detect-blockers mode against `pid`."""
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "profiler",
            str(pid),
            "--detect-blockers",
            "--block-threshold-ms",
            str(threshold_ms),
            "--blocker-output",
            str(output_path),
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 0, f"CLI failed: stdout={proc.stdout!r} stderr={proc.stderr!r}"
    # Trigger a fast request so sys.remote_exec runs at the next event-loop safe point.
    _http_get("/health")
    time.sleep(0.2)


def test_detects_block_route_and_ignores_fast_routes(tmp_path: Path) -> None:
    out_file = tmp_path / "blockers-default.jsonl"
    proc, real_pid = _start_target_app()
    try:
        _inject_detector(real_pid, threshold_ms=20.0, output_path=out_file)

        # Fast routes must not trigger blocker events at the 20 ms threshold.
        for _ in range(5):
            _http_get("/health")
            _http_get("/work")

        time.sleep(0.8)
        assert read_blocker_events(out_file) == []

        # Hit the 50 ms blocking route 5 times.
        for _ in range(5):
            _http_get("/block")

        time.sleep(0.8)
        events = read_blocker_events(out_file)
        assert len(events) >= 1
        assert any(
            ev.duration_ms >= 40.0
            and "block" in ev.callback.lower()
            and ev.source_file is not None
            and ev.source_file.endswith("main.py")
            for ev in events
        ), f"unexpected blocker events: {events}"
    finally:
        _stop_target_app(proc)


def test_custom_threshold_suppresses_shorter_blocks(tmp_path: Path) -> None:
    out_file = tmp_path / "blockers-100ms.jsonl"
    proc, real_pid = _start_target_app()
    try:
        _inject_detector(real_pid, threshold_ms=100.0, output_path=out_file)

        for _ in range(3):
            _http_get("/block")

        time.sleep(0.8)
        assert read_blocker_events(out_file) == []
    finally:
        _stop_target_app(proc)


def test_detector_disable_and_cleanup(tmp_path: Path) -> None:
    out_file = tmp_path / "blockers-cleanup.jsonl"
    detector = BlockerDetector(
        threshold_ms=20.0,
        output_path=out_file,
        flush_interval_sec=0.05,
    )
    detector.start()
    tool_id = detector.tool_id
    assert detector.is_active
    assert tool_id is not None
    assert sys.monitoring.get_tool(tool_id) is not None

    async def _blocking_callback() -> None:
        time.sleep(0.05)

    asyncio.run(_blocking_callback())
    flushed = detector.stop()
    assert not detector.is_active
    assert detector.tool_id is None
    assert sys.monitoring.get_tool(tool_id) is None
    assert flushed >= 0

    events_after_stop = read_blocker_events(out_file)
    assert len(events_after_stop) >= 1
    count_before = len(events_after_stop)

    # Second stop() is a safe no-op.
    assert detector.stop() == 0

    # After disable/cleanup, another blocking call must not be recorded.
    asyncio.run(_blocking_callback())
    assert len(read_blocker_events(out_file)) == count_before


def test_read_blocker_events_synthetic_fixture(tmp_path: Path) -> None:
    """SYNTHETIC fixture test for the JSONL reader format."""
    synthetic_path = tmp_path / "synthetic-blockers.jsonl"
    synthetic_rows = [
        {
            "duration_ms": 51.25,
            "callback": "synthetic_handler",
            "source_file": "synthetic/app.py",
            "source_line": 42,
            "timestamp": "2026-12-22T00:00:00+00:00",
            "thread_id": 1234,
            "unwound": False,
        },
        {
            "duration_ms": 88.5,
            "callback": "synthetic_unwind_handler",
            "source_file": None,
            "source_line": None,
            "timestamp": "2026-12-22T00:00:01+00:00",
            "thread_id": 1234,
            "unwound": True,
        },
    ]
    synthetic_path.write_text(
        "\n".join(json.dumps(row) for row in synthetic_rows) + "\n",
        encoding="utf-8",
    )

    events = read_blocker_events(synthetic_path)
    assert events == [
        BlockerEvent(
            duration_ms=51.25,
            callback="synthetic_handler",
            source_file="synthetic/app.py",
            source_line=42,
            timestamp="2026-12-22T00:00:00+00:00",
            thread_id=1234,
            unwound=False,
        ),
        BlockerEvent(
            duration_ms=88.5,
            callback="synthetic_unwind_handler",
            source_file=None,
            source_line=None,
            timestamp="2026-12-22T00:00:01+00:00",
            thread_id=1234,
            unwound=True,
        ),
    ]


@pytest.mark.parametrize("bad_threshold", ["0", "-10", "nan", "100000"])
def test_cli_rejects_invalid_block_threshold(bad_threshold: str) -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "profiler",
            "12345",
            "--detect-blockers",
            "--block-threshold-ms",
            bad_threshold,
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode != 0
    assert "invalid --block-threshold-ms" in proc.stderr
    assert "Traceback" not in proc.stderr


def test_cli_help_lists_blocker_options() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "profiler", "--help"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 0
    for flag in ("--detect-blockers", "--block-threshold-ms", "--blocker-output"):
        assert flag in proc.stdout
