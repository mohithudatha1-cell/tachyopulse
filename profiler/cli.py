"""CLI entrypoint for TachyonPulse external profiler."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import math
import os
import sys
from pathlib import Path
from typing import Sequence

from profiler.blocker import DEFAULT_THRESHOLD_MS
from profiler.blocker_inject import write_inject_script
from profiler.sampler import ASYNC_MODES, SamplerError, capture_raw_samples

DEFAULT_DURATION_SECONDS = 10.0
MIN_DURATION_SECONDS = 0.1
MAX_DURATION_SECONDS = 3600.0

MIN_BLOCK_THRESHOLD_MS = 0.1
MAX_BLOCK_THRESHOLD_MS = 60_000.0

DEFAULT_RATE_HZ = 100
MIN_RATE_HZ = 1
MAX_RATE_HZ = 10_000

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5


def _is_process_running_windows(pid: int) -> bool:
    """Return True if a Windows process with `pid` is currently running."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [
        ctypes.wintypes.DWORD,
        ctypes.wintypes.BOOL,
        ctypes.wintypes.DWORD,
    ]
    kernel32.OpenProcess.restype = ctypes.wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [
        ctypes.wintypes.HANDLE,
        ctypes.POINTER(ctypes.wintypes.DWORD),
    ]
    kernel32.GetExitCodeProcess.restype = ctypes.wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
    kernel32.CloseHandle.restype = ctypes.wintypes.BOOL

    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        # Access denied means the process exists, though we lack permission to query it.
        return ctypes.get_last_error() == _ERROR_ACCESS_DENIED

    try:
        exit_code = ctypes.wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False
        return exit_code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def is_process_running(pid: int) -> bool:
    """Return True if a process with `pid` currently exists and is running."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _is_process_running_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def parse_pid(raw_pid: str) -> int:
    """Parse and validate the PID string as a positive integer."""
    try:
        pid = int(raw_pid)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid PID {raw_pid!r}: must be a positive integer"
        ) from exc

    if pid <= 0:
        raise argparse.ArgumentTypeError(
            f"invalid PID {pid}: must be a positive integer greater than 0"
        )
    return pid


def parse_duration(raw_duration: str) -> float:
    """Parse and validate --duration in seconds."""
    try:
        duration = float(raw_duration)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid --duration {raw_duration!r}: must be a number"
        ) from exc

    if not math.isfinite(duration) or duration < MIN_DURATION_SECONDS or duration > MAX_DURATION_SECONDS:
        raise argparse.ArgumentTypeError(
            f"invalid --duration {duration}: must be between {MIN_DURATION_SECONDS} and {MAX_DURATION_SECONDS} seconds"
        )
    return duration


def parse_rate(raw_rate: str) -> int:
    """Parse and validate --rate in Hz."""
    try:
        rate = int(raw_rate)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid --rate {raw_rate!r}: must be an integer"
        ) from exc

    if rate < MIN_RATE_HZ or rate > MAX_RATE_HZ:
        raise argparse.ArgumentTypeError(
            f"invalid --rate {rate}: must be between {MIN_RATE_HZ} and {MAX_RATE_HZ} Hz"
        )
    return rate


def parse_threshold_ms(raw_threshold: str) -> float:
    """Parse and validate --block-threshold-ms in milliseconds."""
    try:
        threshold = float(raw_threshold)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid --block-threshold-ms {raw_threshold!r}: must be a number"
        ) from exc

    if (
        not math.isfinite(threshold)
        or threshold < MIN_BLOCK_THRESHOLD_MS
        or threshold > MAX_BLOCK_THRESHOLD_MS
    ):
        raise argparse.ArgumentTypeError(
            f"invalid --block-threshold-ms {threshold}: must be between "
            f"{MIN_BLOCK_THRESHOLD_MS} and {MAX_BLOCK_THRESHOLD_MS} ms"
        )
    return threshold


def parse_output(raw_output: str) -> Path:
    """Parse and validate --output file path."""
    if not raw_output.strip():
        raise argparse.ArgumentTypeError("invalid --output: path must not be empty")
    path = Path(raw_output)
    if path.exists() and path.is_dir():
        raise argparse.ArgumentTypeError(
            f"invalid --output {raw_output!r}: path is an existing directory"
        )
    return path


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for `python -m profiler`."""
    parser = argparse.ArgumentParser(
        prog="python -m profiler",
        description=(
            "TachyonPulse external profiler CLI. "
            "Validates target process PID and sampling options before attaching."
        ),
    )
    parser.add_argument(
        "pid",
        type=parse_pid,
        help="Target Python process ID (positive integer, running process, not own PID).",
    )
    parser.add_argument(
        "--duration",
        type=parse_duration,
        default=DEFAULT_DURATION_SECONDS,
        help=(
            f"Sampling duration in seconds "
            f"({MIN_DURATION_SECONDS}..{MAX_DURATION_SECONDS}, default: {DEFAULT_DURATION_SECONDS})."
        ),
    )
    parser.add_argument(
        "--rate",
        type=parse_rate,
        default=DEFAULT_RATE_HZ,
        help=(
            f"Sampling rate in Hz "
            f"({MIN_RATE_HZ}..{MAX_RATE_HZ}, default: {DEFAULT_RATE_HZ})."
        ),
    )
    parser.add_argument(
        "--async-aware",
        action="store_true",
        help="Enable async task/coroutine stack attribution via Tachyon async sampling.",
    )
    parser.add_argument(
        "--async-mode",
        choices=ASYNC_MODES,
        default="all",
        help="Async profiling mode when --async-aware is set: 'running' or 'all' (default: all).",
    )
    parser.add_argument(
        "--output",
        type=parse_output,
        default=None,
        help="Optional output file path for folded stacks or report.",
    )
    parser.add_argument(
        "--detect-blockers",
        action="store_true",
        help=(
            "Inject the sys.monitoring event-loop blocker detector into the target PID "
            "via sys.remote_exec instead of sampling stacks."
        ),
    )
    parser.add_argument(
        "--block-threshold-ms",
        type=parse_threshold_ms,
        default=DEFAULT_THRESHOLD_MS,
        help=(
            f"Threshold in milliseconds for --detect-blockers "
            f"({MIN_BLOCK_THRESHOLD_MS}..{MAX_BLOCK_THRESHOLD_MS}, default: {DEFAULT_THRESHOLD_MS})."
        ),
    )
    parser.add_argument(
        "--blocker-output",
        type=parse_output,
        default=None,
        help=(
            "Output JSONL file path for --detect-blockers "
            "(default: benchmarks/results/blockers-<pid>.jsonl)."
        ),
    )
    return parser


def validate_target_pid(pid: int) -> str | None:
    """Validate runtime PID constraints. Return an error message or None if valid."""
    if pid == os.getpid():
        return f"invalid PID {pid}: cannot profile the profiler CLI's own process"
    if not is_process_running(pid):
        return f"process with PID {pid} does not exist or has already exited"
    return None


def _run_blocker_detection(args: argparse.Namespace) -> int:
    """Inject the event-loop blocker detector into ``args.pid`` via sys.remote_exec."""
    if not hasattr(sys, "remote_exec"):
        print(
            "error: sys.remote_exec is not available in this Python build; "
            "cannot inject blocker detector into a live process",
            file=sys.stderr,
        )
        return 1

    repo_root = Path(__file__).resolve().parent.parent
    output_path = (
        args.blocker_output
        if args.blocker_output is not None
        else Path("benchmarks") / "results" / f"blockers-{args.pid}.jsonl"
    )
    script_path = write_inject_script(
        repo_root=repo_root,
        threshold_ms=args.block_threshold_ms,
        output_path=output_path,
    )
    try:
        sys.remote_exec(args.pid, str(script_path))
    except Exception as exc:
        msg = str(exc)
        if "PyRuntime" in msg:
            print(
                f"error: failed to attach to PID {args.pid}: {msg}. "
                "On Windows inside a venv, pass the actual Python child PID printed by "
                "target_app rather than the venv launcher wrapper PID.",
                file=sys.stderr,
            )
        else:
            print(f"error: sys.remote_exec failed for PID {args.pid}: {msg}", file=sys.stderr)
        return 1

    print(
        f"Injected event-loop blocker detector into PID {args.pid} "
        f"(threshold={args.block_threshold_ms}ms) -> {output_path}"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the profiler CLI and return an exit status code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    error = validate_target_pid(args.pid)
    if error is not None:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if args.detect_blockers:
        return _run_blocker_detection(args)

    try:
        result = capture_raw_samples(
            args.pid,
            duration_sec=args.duration,
            rate_hz=args.rate,
            async_aware=args.async_aware,
            async_mode=args.async_mode,
            output_path=args.output,
        )
    except SamplerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if result.ended_early and result.actual_duration_sec is not None:
        print(
            f"warning: capture ended early at {result.actual_duration_sec:.2f}s "
            f"before requested --duration {result.duration_sec:.2f}s "
            f"(target PID {result.pid} exited); keeping partial capture",
            file=sys.stderr,
        )

    print(
        f"Saved raw samples for PID {result.pid} "
        f"(duration={result.duration_sec}s, rate={result.rate_hz}Hz, "
        f"interval_usec={result.sample_interval_usec}, async_aware={result.async_aware}) "
        f"to {result.output_path} ({result.bytes_written} bytes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
