"""External stack sampling using Python 3.15 Tachyon (`profiling.sampling`)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import time

from profiling.sampling import CollapsedStackCollector, JsonlCollector
from profiling.sampling.sample import SampleProfiler

ASYNC_MODES = ("running", "all")


class SamplerError(RuntimeError):
    """Raised when attaching to or sampling a target process fails cleanly."""


@dataclass(frozen=True)
class SampleResult:
    """Metadata returned after capturing and exporting raw stack samples."""

    pid: int
    duration_sec: float
    rate_hz: int
    sample_interval_usec: int
    async_aware: bool
    output_path: Path
    bytes_written: int
    async_mode: str = "all"
    actual_duration_sec: float | None = None
    ended_early: bool = False


def default_output_path(pid: int, ext: str = "folded") -> Path:
    """Return the default raw sample path `benchmarks/results/raw-<pid>-<timestamp>.<ext>`."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path("benchmarks") / "results" / f"raw-{pid}-{timestamp}.{ext}"


def rate_hz_to_interval_usec(rate_hz: int) -> int:
    """Convert a sampling rate in Hz to `sample_interval_usec`."""
    if rate_hz <= 0:
        raise ValueError(f"rate_hz must be positive, got {rate_hz}")
    return max(1, round(1_000_000 / rate_hz))


def _format_attach_error(pid: int, exc: BaseException) -> str:
    """Convert low-level attach/sampling exceptions into a user-friendly message."""
    detail = str(exc.code) if isinstance(exc, SystemExit) and exc.code is not None else str(exc)
    lowered = detail.lower()
    if isinstance(exc, PermissionError) or "access is denied" in lowered or "permission" in lowered:
        return f"permission denied while attaching to PID {pid}: {detail}"
    if isinstance(exc, ProcessLookupError) or "no such process" in lowered:
        return f"target process PID {pid} exited before or during sampling: {detail}"
    return f"failed to attach or sample PID {pid}: {detail or type(exc).__name__}"


def capture_raw_samples(
    pid: int,
    *,
    duration_sec: float,
    rate_hz: int,
    async_aware: bool = False,
    async_mode: str = "all",
    output_path: Path | None = None,
) -> SampleResult:
    """Attach to `pid`, sample all threads non-blockingly, and export raw stacks."""
    if async_mode not in ASYNC_MODES:
        raise ValueError(f"async_mode must be one of {ASYNC_MODES}, got {async_mode!r}")

    interval_usec = rate_hz_to_interval_usec(rate_hz)
    target_path = output_path if output_path is not None else default_output_path(pid)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    if target_path.suffix.lower() == ".jsonl":
        collector = JsonlCollector(interval_usec)
    else:
        collector = CollapsedStackCollector(interval_usec)

    profiler_async_arg: str | bool = async_mode if async_aware else False
    started_at = time.monotonic()
    try:
        profiler = SampleProfiler(
            pid,
            interval_usec,
            True,  # all_threads
            blocking=False,
        )
        profiler.sample(
            collector,
            duration_sec=duration_sec,
            async_aware=profiler_async_arg,
        )
        collector.export(str(target_path))
    except (Exception, SystemExit) as exc:
        raise SamplerError(_format_attach_error(pid, exc)) from exc

    actual_duration_sec = time.monotonic() - started_at
    ended_early = actual_duration_sec < (duration_sec * 0.85)

    if not target_path.exists():
        raise SamplerError(f"sampling finished for PID {pid}, but no output file was written to {target_path}")

    bytes_written = target_path.stat().st_size
    return SampleResult(
        pid=pid,
        duration_sec=duration_sec,
        rate_hz=rate_hz,
        sample_interval_usec=interval_usec,
        async_aware=async_aware,
        output_path=target_path,
        bytes_written=bytes_written,
        async_mode=async_mode,
        actual_duration_sec=actual_duration_sec,
        ended_early=ended_early,
    )
