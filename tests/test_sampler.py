"""Tests for profiler.sampler raw stack capture and error handling."""

from __future__ import annotations

import importlib.util
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from profiler.sampler import (
    SamplerError,
    capture_raw_samples,
    default_output_path,
    rate_hz_to_interval_usec,
)

_TACHYON_AVAILABLE = importlib.util.find_spec("profiling.sampling.sample") is not None
_SKIP_REAL_ATTACH = os.environ.get("TACHYONPULSE_SKIP_REAL_ATTACH") == "1" or not _TACHYON_AVAILABLE
_SKIP_REASON = (
    "Tachyon external attach disabled via TACHYONPULSE_SKIP_REAL_ATTACH=1"
    if os.environ.get("TACHYONPULSE_SKIP_REAL_ATTACH") == "1"
    else "profiling.sampling.sample is not available in this Python runtime"
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(base_url: str, timeout_sec: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(f"{base_url}/health", timeout=1.0)
            if resp.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise TimeoutError(f"target_app did not become healthy at {base_url} within {timeout_sec}s")


def test_rate_hz_to_interval_usec() -> None:
    assert rate_hz_to_interval_usec(100) == 10_000
    assert rate_hz_to_interval_usec(1000) == 1_000
    with pytest.raises(ValueError, match="positive"):
        rate_hz_to_interval_usec(0)


def test_default_output_path_format() -> None:
    path = default_output_path(4242)
    assert path.parent == Path("benchmarks") / "results"
    assert re.match(r"^raw-4242-\d{8}T\d{6}Z\.folded$", path.name)


def test_attach_failure_raises_sampler_error(tmp_path: Path) -> None:
    with pytest.raises(SamplerError, match="failed to attach or sample PID 99999999"):
        capture_raw_samples(
            99999999,
            duration_sec=0.5,
            rate_hz=100,
            output_path=tmp_path / "fail.folded",
        )


@pytest.mark.skipif(_SKIP_REAL_ATTACH, reason=_SKIP_REASON)
def test_real_attach_captures_target_app_stacks(tmp_path: Path) -> None:
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    target = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "target_app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    stop_load = threading.Event()

    def _drive_cpu() -> None:
        while not stop_load.is_set():
            try:
                httpx.get(f"{base_url}/cpu", params={"duration_ms": 150}, timeout=2.0)
            except httpx.HTTPError:
                break

    load_thread = threading.Thread(target=_drive_cpu, daemon=True)
    try:
        _wait_for_health(base_url)
        load_thread.start()

        out_file = tmp_path / "target-raw.folded"
        result = capture_raw_samples(
            target.pid,
            duration_sec=1.5,
            rate_hz=100,
            async_aware=False,
            output_path=out_file,
        )

        assert result.output_path == out_file
        assert out_file.exists()
        assert result.bytes_written > 0

        content = out_file.read_text(encoding="utf-8")
        assert "main.py:_cpu_burn" in content or "main.py:cpu" in content

        health_after = httpx.get(f"{base_url}/health", timeout=2.0)
        assert health_after.status_code == 200
    finally:
        stop_load.set()
        load_thread.join(timeout=2.0)
        target.terminate()
        target.wait(timeout=5)


@pytest.mark.skipif(_SKIP_REAL_ATTACH, reason=_SKIP_REASON)
def test_target_exiting_mid_sampling_handled_cleanly(tmp_path: Path) -> None:
    target = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys, time; print('ready', flush=True); time.sleep(0.5)",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert target.stdout is not None
        assert target.stdout.readline().strip() == "ready"
        out_file = tmp_path / "mid-exit.folded"
        result = capture_raw_samples(
            target.pid,
            duration_sec=2.0,
            rate_hz=100,
            output_path=out_file,
        )
        assert result.output_path == out_file
        assert out_file.exists()
    finally:
        target.wait(timeout=5)
