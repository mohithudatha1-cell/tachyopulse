"""Allow running `python -m profiler`."""

from __future__ import annotations

from profiler.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
