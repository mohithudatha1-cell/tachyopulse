"""End-to-end PID sampling workflow tests with target_app and profiler as separate processes."""

from __future__ import annotations

import importlib.util
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from profiler.convert import convert_raw
from profiler.schema import load_capture, save_capture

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


def _start_target_app(port: int) -> subprocess.Popen[str]:
    return subprocess.Popen(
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


def _run_profiler_subprocess(pid: int, duration_s: float, output_path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "profiler",
            str(pid),
            "--duration",
            str(duration_s),
            "--output",
            str(output_path),
        ],
        capture_output=True,
        text=True,
        timeout=duration_s + 15,
    )


def _start_cpu_and_block_load(base_url: str) -> tuple[threading.Event, threading.Thread]:
    stop_event = threading.Event()

    def _drive() -> None:
        while not stop_event.is_set():
            try:
                httpx.get(f"{base_url}/cpu", params={"iterations": 800_000}, timeout=3.0)
                if stop_event.is_set():
                    break
                httpx.get(f"{base_url}/block", params={"duration_ms": 100}, timeout=3.0)
            except httpx.HTTPError:
                break

    thread = threading.Thread(target=_drive, daemon=True)
    thread.start()
    return stop_event, thread


@pytest.mark.skipif(_SKIP_REAL_ATTACH, reason=_SKIP_REASON)
def test_e2e_folded_sampling_and_round_trip(tmp_path: Path) -> None:
    """Start target_app, drive /cpu and /block, sample to .folded, and verify round-trip."""
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    target = _start_target_app(port)
    stop_load: threading.Event | None = None
    load_thread: threading.Thread | None = None

    try:
        _wait_for_health(base_url)
        stop_load, load_thread = _start_cpu_and_block_load(base_url)

        folded_path = tmp_path / "e2e.folded"
        proc = _run_profiler_subprocess(target.pid, 3.0, folded_path)
        assert proc.returncode == 0, f"profiler failed: {proc.stderr}"
        assert folded_path.exists()
        assert folded_path.stat().st_size > 0

        content = folded_path.read_text(encoding="utf-8")
        assert "main.py:block" in content
        assert "main.py:cpu" in content or "main.py:_cpu_burn" in content

        health_after = httpx.get(f"{base_url}/health", timeout=2.0)
        assert health_after.status_code == 200

        # Round-trip normalized Capture from real .folded output.
        capture = convert_raw(folded_path, pid=target.pid, rate_hz=100, duration_s=3.0)
        assert len(capture.samples) > 0
        assert any(len(sample.frames) > 1 for sample in capture.samples)

        norm_path = tmp_path / "e2e-normalized.jsonl"
        save_capture(norm_path, capture)
        loaded = load_capture(norm_path)
        assert loaded == capture
        assert len(loaded.samples) == len(capture.samples)
        assert any(len(sample.frames) > 1 for sample in loaded.samples)
    finally:
        if stop_load is not None:
            stop_load.set()
        if load_thread is not None:
            load_thread.join(timeout=2.0)
        target.terminate()
        target.wait(timeout=5)


@pytest.mark.skipif(_SKIP_REAL_ATTACH, reason=_SKIP_REASON)
def test_e2e_jsonl_sampling(tmp_path: Path) -> None:
    """Start target_app, drive /cpu and /block, and sample to .jsonl in a separate process."""
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    target = _start_target_app(port)
    stop_load: threading.Event | None = None
    load_thread: threading.Thread | None = None

    try:
        _wait_for_health(base_url)
        stop_load, load_thread = _start_cpu_and_block_load(base_url)

        jsonl_path = tmp_path / "e2e.jsonl"
        proc = _run_profiler_subprocess(target.pid, 3.0, jsonl_path)
        assert proc.returncode == 0, f"profiler failed: {proc.stderr}"
        assert jsonl_path.exists()
        assert jsonl_path.stat().st_size > 0

        content = jsonl_path.read_text(encoding="utf-8")
        assert "target_app\\\\main.py" in content or "target_app/main.py" in content
        assert '"block"' in content
        assert '"_cpu_burn"' in content or '"cpu"' in content

        health_after = httpx.get(f"{base_url}/health", timeout=2.0)
        assert health_after.status_code == 200
    finally:
        if stop_load is not None:
            stop_load.set()
        if load_thread is not None:
            load_thread.join(timeout=2.0)
        target.terminate()
        target.wait(timeout=5)


@pytest.mark.skipif(_SKIP_REAL_ATTACH, reason=_SKIP_REASON)
def test_e2e_target_killed_mid_sampling_clean_error(tmp_path: Path) -> None:
    """Killing the target mid-sampling stops early, exports partial capture, and exits 0 without a traceback."""
    import re

    target = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import time; print('ready', flush=True); time.sleep(30)",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert target.stdout is not None
        assert target.stdout.readline().strip() == "ready"

        out_path = tmp_path / "killed-mid-sample.folded"
        duration_s = 3
        rate_hz = 100
        profiler_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "profiler",
                str(target.pid),
                "--duration",
                str(duration_s),
                "--rate",
                str(rate_hz),
                "--output",
                str(out_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.6)
            target.kill()
            target.wait(timeout=5)
            stdout, stderr = profiler_proc.communicate(timeout=10)
            assert profiler_proc.returncode == 0
            assert "Traceback" not in stderr
            assert "Traceback" not in stdout
            assert "warning: capture ended early" in stderr
            assert out_path.exists()
            assert out_path.stat().st_size > 0
            match = re.search(r"Captured (\d+) samples", stdout)
            assert match is not None, f"Expected sample count in stdout, got: {stdout!r}"
            captured_samples = int(match.group(1))
            assert captured_samples < duration_s * rate_hz
        finally:
            if profiler_proc.poll() is None:
                profiler_proc.kill()
                profiler_proc.wait(timeout=5)
    finally:
        if target.poll() is None:
            target.kill()
            target.wait(timeout=5)


def test_e2e_nonexistent_pid_exits_one(tmp_path: Path) -> None:
    """Passing a nonexistent PID to the profiler CLI exits with code 1 and no traceback."""
    out_path = tmp_path / "nonexistent.folded"
    proc = _run_profiler_subprocess(99_999_999, 1.0, out_path)
    assert proc.returncode == 1
    assert "Traceback" not in proc.stderr
    assert "error:" in proc.stderr.lower()


@pytest.mark.skipif(_SKIP_REAL_ATTACH, reason=_SKIP_REASON)
def test_e2e_async_aware_chain_reconstruction(tmp_path: Path) -> None:
    """Verify --async-aware captures real /chain await stacks (outer -> middle -> inner)."""
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    target = _start_target_app(port)
    stop_event = threading.Event()

    def _drive_chain() -> None:
        while not stop_event.is_set():
            try:
                httpx.get(
                    f"{base_url}/chain",
                    params={"depth": 4, "duration_ms": 120},
                    timeout=3.0,
                )
            except httpx.HTTPError:
                break

    load_thread = threading.Thread(target=_drive_chain, daemon=True)
    try:
        _wait_for_health(base_url)
        load_thread.start()

        out_path = tmp_path / "async-chain.folded"
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "profiler",
                str(target.pid),
                "--duration",
                "2",
                "--async-aware",
                "--output",
                str(out_path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert proc.returncode == 0, f"profiler failed: {proc.stderr}"
        assert out_path.exists()
        content = out_path.read_text(encoding="utf-8")
        assert "_chain_outer" in content
        assert "_chain_middle" in content
        assert "_chain_inner" in content

        capture = convert_raw(out_path, pid=target.pid, rate_hz=100, duration_s=2.0, async_aware=True)
        assert any(s.is_async and s.task_id is not None for s in capture.samples)
        chain_samples = [
            s for s in capture.samples
            if any(f.function == "_chain_inner" for f in s.frames)
        ]
        assert chain_samples
        assert any(
            {"_chain_outer", "_chain_middle", "_chain_inner"}.issubset({f.function for f in s.frames})
            for s in chain_samples
        )

        norm_path = tmp_path / "async-chain-normalized.jsonl"
        save_capture(norm_path, capture)
        assert load_capture(norm_path) == capture
    finally:
        stop_event.set()
        load_thread.join(timeout=2.0)
        target.terminate()
        target.wait(timeout=5)
