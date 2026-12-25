"""In-process event-loop blocker detector using Python 3.15 sys.monitoring.

Times each invocation of ``asyncio.events.Handle._run`` using code-object-local
``PY_START``, ``PY_RETURN``, and ``PY_UNWIND`` events so other Python functions
incur no monitoring callbacks. Callbacks whose wall-clock execution time meets
or exceeds ``threshold_ms`` are appended to an in-memory buffer and written as
JSON Lines from a background flush thread (and on exit/stop).
"""

from __future__ import annotations

import asyncio
import atexit
import functools
import json
import sys
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_THRESHOLD_MS = 20.0
DEFAULT_FLUSH_INTERVAL_SEC = 0.5

_HANDLE_RUN_CODE = asyncio.events.Handle._run.__code__
_TOOL_NAME = "tachyonpulse_blocker"

# Module-level active detector so repeated injections replace cleanly.
_active_detector: BlockerDetector | None = None
_active_lock = threading.Lock()


class BlockerDetectorError(RuntimeError):
    """Raised when the blocker detector cannot be installed or configured."""


@dataclass(frozen=True)
class BlockerEvent:
    """Single recorded event-loop blocking callback."""

    duration_ms: float
    callback: str
    source_file: str | None
    source_line: int | None
    timestamp: str
    thread_id: int
    unwound: bool = False

    def to_json(self) -> str:
        return json.dumps(asdict(self), separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlockerEvent:
        required = ("duration_ms", "callback", "timestamp", "thread_id")
        missing = [k for k in required if k not in data]
        if missing:
            raise ValueError(f"blocker event missing required fields: {missing}")
        return cls(
            duration_ms=float(data["duration_ms"]),
            callback=str(data["callback"]),
            source_file=str(data["source_file"]) if data.get("source_file") is not None else None,
            source_line=int(data["source_line"]) if data.get("source_line") is not None else None,
            timestamp=str(data["timestamp"]),
            thread_id=int(data["thread_id"]),
            unwound=bool(data.get("unwound", False)),
        )


def read_blocker_events(path: Path | str) -> list[BlockerEvent]:
    """Read blocker events from a JSON Lines file."""
    file_path = Path(path)
    if not file_path.exists():
        return []
    events: list[BlockerEvent] = []
    with file_path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                data = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSON on line {line_no} of {file_path}: {exc}") from exc
            if not isinstance(data, dict):
                raise ValueError(f"expected JSON object on line {line_no} of {file_path}")
            events.append(BlockerEvent.from_dict(data))
    return events


def _unwrap_callback(callback: Any) -> Any:
    """Unwrap functools.partial layers to inspect the underlying callable."""
    seen: set[int] = set()
    current = callback
    while isinstance(current, functools.partial) and id(current) not in seen:
        seen.add(id(current))
        current = current.func
    return current


def _extract_coro_info(coro: Any) -> tuple[str, str | None, int | None]:
    """Walk an asyncio coroutine await chain and return (qualname, file, line)."""
    chain: list[Any] = []
    seen: set[int] = set()
    current = coro
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(current)
        current = getattr(current, "cr_await", None)

    target = chain[-1]
    name = getattr(target, "__qualname__", None) or getattr(target, "__name__", None) or repr(target)
    code = getattr(target, "cr_code", None)
    if code is not None:
        return (str(name), code.co_filename, code.co_firstlineno)
    return (str(name), None, None)


def _extract_asgi_scope(coro: Any) -> dict[str, Any] | None:
    """Return the ASGI scope dict from a coroutine frame if present."""
    fr = getattr(coro, "cr_frame", None)
    if fr is None:
        return None
    slf = fr.f_locals.get("self")
    scope = getattr(slf, "scope", None)
    return scope if isinstance(scope, dict) else None


def _extract_callback_info(
    callback: Any,
    scope: dict[str, Any] | None = None,
) -> tuple[str, str | None, int | None]:
    """Extract (qualname_or_name, source_file, source_line) from a Handle callback."""
    if callback is None:
        return ("<unknown>", None, None)

    # Prefer the resolved ASGI route endpoint when available (populated by
    # Starlette/FastAPI in-place inside `scope` before running the handler).
    if isinstance(scope, dict):
        endpoint = scope.get("endpoint")
        if endpoint is not None:
            ep_unwrapped = _unwrap_callback(endpoint)
            ep_code = getattr(ep_unwrapped, "__code__", None)
            ep_name = (
                getattr(ep_unwrapped, "__qualname__", None)
                or getattr(ep_unwrapped, "__name__", None)
                or repr(ep_unwrapped)
            )
            if ep_code is not None:
                return (str(ep_name), ep_code.co_filename, ep_code.co_firstlineno)
            return (str(ep_name), None, None)

    cb = _unwrap_callback(callback)

    # asyncio.Task.__step wrapper: inspect the underlying coroutine chain.
    cb_self = getattr(cb, "__self__", None)
    if isinstance(cb_self, asyncio.Task):
        get_coro = getattr(cb_self, "get_coro", None)
        if callable(get_coro):
            coro = get_coro()
            if coro is not None:
                name, source_file, source_line = _extract_coro_info(coro)
                if isinstance(scope, dict) and scope.get("path"):
                    return (f"{name} ({scope['path']})", source_file, source_line)
                return (name, source_file, source_line)

    code = getattr(cb, "__code__", None)
    name = getattr(cb, "__qualname__", None) or getattr(cb, "__name__", None) or repr(cb)
    if code is not None:
        return (str(name), code.co_filename, code.co_firstlineno)

    return (str(name), None, None)


def _choose_tool_id(preferred: int | None = None) -> int:
    """Pick an available sys.monitoring tool ID."""
    monitoring = sys.monitoring
    candidates = (
        [preferred]
        if preferred is not None
        else [
            monitoring.PROFILER_ID,
            monitoring.COVERAGE_ID,
            monitoring.DEBUGGER_ID,
            monitoring.OPTIMIZER_ID,
        ]
    )
    for tool_id in candidates:
        if monitoring.get_tool(tool_id) is None:
            return tool_id
    raise BlockerDetectorError(
        f"no free sys.monitoring tool ID available (checked {candidates})"
    )


class BlockerDetector:
    """Detects asyncio Handle._run callbacks exceeding a duration threshold."""

    def __init__(
        self,
        *,
        threshold_ms: float = DEFAULT_THRESHOLD_MS,
        output_path: Path | str | None = None,
        flush_interval_sec: float = DEFAULT_FLUSH_INTERVAL_SEC,
        tool_id: int | None = None,
    ) -> None:
        if threshold_ms <= 0:
            raise ValueError(f"threshold_ms must be > 0, got {threshold_ms}")
        self.threshold_ms = float(threshold_ms)
        self.threshold_ns = int(self.threshold_ms * 1_000_000)
        self.output_path = (
            Path(output_path)
            if output_path is not None
            else Path("benchmarks") / "results" / f"blockers-{__import__('os').getpid()}.jsonl"
        )
        self.flush_interval_sec = float(flush_interval_sec)
        self._requested_tool_id = tool_id
        self._tool_id: int | None = None
        self._installed = False

        # Per-thread stack of (start_ns, callback, coro_hint) to handle nesting.
        self._local = threading.local()
        # Hot-path buffer: callbacks append raw tuples only (no I/O in hook).
        self._buffer: list[tuple[float, Any, float, int, bool]] = []
        self._buffer_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._flush_thread: threading.Thread | None = None
        self._atexit_registered = False

    def _on_start(self, code: Any, instruction_offset: int) -> Any:
        if code is not _HANDLE_RUN_CODE:
            return sys.monitoring.DISABLE
        frame = sys._getframe(1)
        handle = frame.f_locals.get("self")
        callback = getattr(handle, "_callback", None) if handle is not None else None
        # Hold a reference to the ASGI scope dict if this is a Task step whose
        # frame is still live; Starlette/FastAPI populates scope["endpoint"]
        # in-place before invoking the route handler.
        scope: dict[str, Any] | None = None
        cb_self = getattr(callback, "__self__", None)
        if isinstance(cb_self, asyncio.Task):
            coro = cb_self.get_coro()
            if coro is not None:
                scope = _extract_asgi_scope(coro)
        stack = getattr(self._local, "stack", None)
        if stack is None:
            stack = []
            self._local.stack = stack
        stack.append((time.perf_counter_ns(), callback, scope))
        return None

    def _finish(self, code: Any, unwound: bool) -> Any:
        if code is not _HANDLE_RUN_CODE:
            return sys.monitoring.DISABLE
        stack = getattr(self._local, "stack", None)
        if not stack:
            return None
        start_ns, callback, scope = stack.pop()
        elapsed_ns = time.perf_counter_ns() - start_ns
        if elapsed_ns >= self.threshold_ns:
            wall_ts = time.time()
            duration_ms = elapsed_ns / 1_000_000.0
            thread_id = threading.get_ident()
            # Resolve callback metadata in memory; no disk I/O in the hook path.
            cb_name, source_file, source_line = _extract_callback_info(callback, scope=scope)
            self._buffer.append(
                (duration_ms, (cb_name, source_file, source_line), wall_ts, thread_id, unwound)
            )
        return None

    def _on_return(self, code: Any, instruction_offset: int, retval: Any) -> Any:
        return self._finish(code, unwound=False)

    def _on_unwind(self, code: Any, instruction_offset: int, exception: BaseException) -> Any:
        return self._finish(code, unwound=True)

    def flush(self) -> int:
        """Drain the in-memory buffer and append JSONL lines to ``output_path``."""
        with self._buffer_lock:
            if not self._buffer:
                return 0
            pending = self._buffer
            self._buffer = []

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        for duration_ms, meta, wall_ts, thread_id, unwound in pending:
            cb_name, source_file, source_line = meta
            iso_ts = datetime.fromtimestamp(wall_ts, tz=timezone.utc).isoformat()
            event = BlockerEvent(
                duration_ms=round(duration_ms, 3),
                callback=cb_name,
                source_file=source_file,
                source_line=source_line,
                timestamp=iso_ts,
                thread_id=thread_id,
                unwound=unwound,
            )
            lines.append(event.to_json() + "\n")

        with self.output_path.open("a", encoding="utf-8") as fh:
            fh.writelines(lines)
        return len(lines)

    def _flush_loop(self) -> None:
        while not self._stop_event.wait(self.flush_interval_sec):
            try:
                self.flush()
            except Exception:
                # Never crash the target process from the background flush thread.
                pass

    def start(self) -> None:
        """Register sys.monitoring hooks on asyncio.events.Handle._run."""
        if self._installed:
            return
        monitoring = sys.monitoring
        tool_id = _choose_tool_id(self._requested_tool_id)
        monitoring.use_tool_id(tool_id, _TOOL_NAME)
        self._tool_id = tool_id

        events = monitoring.events.PY_START | monitoring.events.PY_RETURN | monitoring.events.PY_UNWIND
        monitoring.register_callback(tool_id, monitoring.events.PY_START, self._on_start)
        monitoring.register_callback(tool_id, monitoring.events.PY_RETURN, self._on_return)
        monitoring.register_callback(tool_id, monitoring.events.PY_UNWIND, self._on_unwind)
        monitoring.set_local_events(tool_id, _HANDLE_RUN_CODE, events)

        self._stop_event.clear()
        if self.flush_interval_sec > 0:
            self._flush_thread = threading.Thread(
                target=self._flush_loop,
                name="tachyonpulse-blocker-flush",
                daemon=True,
            )
            self._flush_thread.start()

        if not self._atexit_registered:
            atexit.register(self.stop)
            self._atexit_registered = True

        self._installed = True

    def stop(self) -> int:
        """Disable monitoring hooks, stop background flushing, and flush remaining events."""
        if not self._installed:
            return 0
        self._installed = False
        monitoring = sys.monitoring
        tool_id = self._tool_id
        if tool_id is not None:
            try:
                monitoring.set_local_events(tool_id, _HANDLE_RUN_CODE, 0)
            except ValueError:
                pass
            for event in (
                monitoring.events.PY_START,
                monitoring.events.PY_RETURN,
                monitoring.events.PY_UNWIND,
            ):
                try:
                    monitoring.register_callback(tool_id, event, None)
                except ValueError:
                    pass
            try:
                monitoring.free_tool_id(tool_id)
            except ValueError:
                pass
            self._tool_id = None

        self._stop_event.set()
        if self._flush_thread is not None:
            self._flush_thread.join(timeout=2.0)
            self._flush_thread = None

        if self._atexit_registered:
            try:
                atexit.unregister(self.stop)
            except Exception:
                pass
            self._atexit_registered = False

        return self.flush()

    @property
    def is_active(self) -> bool:
        return self._installed

    @property
    def tool_id(self) -> int | None:
        return self._tool_id


def install_blocker_detector(
    *,
    threshold_ms: float = DEFAULT_THRESHOLD_MS,
    output_path: Path | str | None = None,
    flush_interval_sec: float = DEFAULT_FLUSH_INTERVAL_SEC,
    tool_id: int | None = None,
) -> BlockerDetector:
    """Install (or replace) the process-wide BlockerDetector."""
    global _active_detector
    with _active_lock:
        if _active_detector is not None:
            _active_detector.stop()
        detector = BlockerDetector(
            threshold_ms=threshold_ms,
            output_path=output_path,
            flush_interval_sec=flush_interval_sec,
            tool_id=tool_id,
        )
        detector.start()
        _active_detector = detector
        return detector


def stop_blocker_detector() -> int:
    """Stop the active process-wide BlockerDetector, if any."""
    global _active_detector
    with _active_lock:
        if _active_detector is None:
            return 0
        detector = _active_detector
        _active_detector = None
        return detector.stop()


def get_active_detector() -> BlockerDetector | None:
    """Return the currently active BlockerDetector, or None."""
    with _active_lock:
        return _active_detector
