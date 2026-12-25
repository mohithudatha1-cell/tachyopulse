"""Remote injection helper for ``sys.remote_exec`` blocker detection.

Generates a small self-contained Python script that attaches
:class:`profiler.blocker.BlockerDetector` inside a live target process.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from profiler.blocker import DEFAULT_FLUSH_INTERVAL_SEC, DEFAULT_THRESHOLD_MS


def build_inject_script(
    *,
    repo_root: Path,
    threshold_ms: float = DEFAULT_THRESHOLD_MS,
    output_path: Path,
    flush_interval_sec: float = DEFAULT_FLUSH_INTERVAL_SEC,
) -> str:
    """Return Python source code suitable for ``sys.remote_exec``."""
    repo_root_str = str(repo_root.resolve())
    output_str = str(output_path.resolve())
    return (
        "import sys\n"
        f"_repo_root = {repo_root_str!r}\n"
        "if _repo_root not in sys.path:\n"
        "    sys.path.insert(0, _repo_root)\n"
        "from profiler.blocker import install_blocker_detector\n"
        "install_blocker_detector(\n"
        f"    threshold_ms={float(threshold_ms)!r},\n"
        f"    output_path={output_str!r},\n"
        f"    flush_interval_sec={float(flush_interval_sec)!r},\n"
        ")\n"
    )


def write_inject_script(
    *,
    repo_root: Path,
    threshold_ms: float = DEFAULT_THRESHOLD_MS,
    output_path: Path,
    flush_interval_sec: float = DEFAULT_FLUSH_INTERVAL_SEC,
) -> Path:
    """Write a temporary injection script and return its path."""
    script_source = build_inject_script(
        repo_root=repo_root,
        threshold_ms=threshold_ms,
        output_path=output_path,
        flush_interval_sec=flush_interval_sec,
    )
    fd, raw_path = tempfile.mkstemp(prefix="tachyonpulse_blocker_inject_", suffix=".py")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(script_source)
    except Exception:
        try:
            os.unlink(raw_path)
        except OSError:
            pass
        raise
    return Path(raw_path)


def _main() -> None:
    """Optional standalone entrypoint using environment variables."""
    repo_root = Path(os.environ.get("TACHYONPULSE_REPO_ROOT", Path(__file__).resolve().parent.parent))
    threshold_ms = float(os.environ.get("TACHYONPULSE_BLOCKER_MS", str(DEFAULT_THRESHOLD_MS)))
    output_raw = os.environ.get("TACHYONPULSE_BLOCKER_OUTPUT")
    output_path = (
        Path(output_raw)
        if output_raw
        else repo_root / "benchmarks" / "results" / f"blockers-{os.getpid()}.jsonl"
    )
    flush_interval_sec = float(
        os.environ.get("TACHYONPULSE_BLOCKER_FLUSH_SEC", str(DEFAULT_FLUSH_INTERVAL_SEC))
    )
    import sys

    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from profiler.blocker import install_blocker_detector

    install_blocker_detector(
        threshold_ms=threshold_ms,
        output_path=output_path,
        flush_interval_sec=flush_interval_sec,
    )


if __name__ == "__main__":
    _main()
