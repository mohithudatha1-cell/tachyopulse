# Event-Loop Blocker Detection (`sys.monitoring`)

TachyonPulse detects long asyncio event-loop callbacks in-process using Python
3.15's `sys.monitoring` API, injected into a live target process via
`sys.remote_exec`.

## Why `sys.remote_exec` (Preferred Path)

On Windows 11 with Python 3.15.3 (`.venv`), `sys.remote_exec(pid, script_path)`
works against a live `target_app` process **when given the actual Python child
process PID** printed by `target_app` (`Starting target_app (PID: <pid>)`).

Passing the Windows venv launcher wrapper PID (the `Popen.pid` returned when
spawning `.venv\Scripts\python.exe`) fails with:

```text
RuntimeError: Failed to find the PyRuntime section in process <launcher_pid> on Windows platform
```

Because `sys.remote_exec` works directly against the real interpreter PID, this
implementation uses the **preferred injection path** (`sys.remote_exec` +
`profiler/blocker_inject.py`) and does **not** modify `target_app/run.py` or add
an opt-in `TACHYONPULSE_BLOCKER_MS` fallback env var.

## Design

### `profiler/blocker.py`

- Uses `sys.monitoring.set_local_events` on `asyncio.events.Handle._run.__code__`
  with events `PY_START | PY_RETURN | PY_UNWIND`. Other Python functions incur no
  monitoring callbacks; each hook also defensively returns
  `sys.monitoring.DISABLE` if called for any other code object.
- Tool ID selection prefers `sys.monitoring.PROFILER_ID` (2), then falls back
  to the first free tool ID in `(COVERAGE_ID, DEBUGGER_ID, OPTIMIZER_ID)`.
- Hot path (`_on_start` / `_finish`):
  - `_on_start` records `(perf_counter_ns(), callback, scope)` on a per-thread
    stack (`threading.local()`). For `asyncio.Task.__step` callbacks whose
    coroutine frame is still live, it keeps a reference to `self.scope` so
    Starlette/FastAPI's in-place `scope["endpoint"]` mutation is visible if the
    step later exceeds the threshold.
  - `_finish` computes elapsed time with `time.perf_counter_ns()`. Only
    callbacks with `elapsed_ns >= threshold_ns` (default `20.0` ms) are
    appended to an in-memory buffer list. **No disk I/O happens in the hook.**
- Safe persistence:
  - A lightweight daemon flush thread drains `self._buffer` every `0.5s`
    (configurable via `flush_interval_sec`) and appends JSON Lines to
    `benchmarks/results/blockers-<pid>.jsonl` (configurable via
    `--blocker-output`).
  - `stop()` (also registered with `atexit`) clears local events, unregisters
    callbacks, frees the `sys.monitoring` tool ID, stops the flush thread, and
    flushes remaining buffered events. `stop()` is idempotent.
- Attribution:
  - If an ASGI `scope` dict has `"endpoint"`, reports the endpoint's
    `__qualname__`, source file, and first line number (e.g., `block` in
    `target_app/main.py:90`).
  - Otherwise walks `asyncio.Task.get_coro()` along `cr_await` for the deepest
    coroutine, or falls back to the callback's `__qualname__` / `__name__` /
    `repr` and code object location.
- Reader helper: `read_blocker_events(path)` parses JSON Lines into
  `BlockerEvent` dataclass instances.

### `profiler/blocker_inject.py`

Generates a small temporary Python script that inserts the repo root onto
`sys.path` and calls `profiler.blocker.install_blocker_detector(...)`. Also
provides a standalone `__main__` entrypoint driven by environment variables.

### CLI (`profiler/cli.py`)

```text
python -m profiler <pid> --detect-blockers [--block-threshold-ms 20] [--blocker-output path]
```

- `--detect-blockers`: inject the detector into `<pid>` via `sys.remote_exec`
  instead of running sampling mode.
- `--block-threshold-ms`: detection threshold in milliseconds
  (`0.1..60000.0`, default `20.0`).
- `--blocker-output`: output JSONL file path (default:
  `benchmarks/results/blockers-<pid>.jsonl`).

Existing sampling mode (`--duration`, `--rate`, `--async-aware`, `--async-mode`,
`--output`) is unchanged.

## Exact Commands

```powershell
# 1. Start the target app and note the printed PID
.\.venv\Scripts\python.exe -m target_app.run
# Output: Starting target_app (PID: 25404)

# 2. Inject the blocker detector (default threshold: 20 ms)
.\.venv\Scripts\python.exe -m profiler 25404 --detect-blockers

# 3. Trigger fast routes and the 50 ms /block route
Invoke-WebRequest http://127.0.0.1:8000/health | Out-Null
Invoke-WebRequest http://127.0.0.1:8000/work | Out-Null
1..5 | ForEach-Object { Invoke-WebRequest http://127.0.0.1:8000/block | Out-Null }

# 4. Inspect recorded blocker events
Get-Content benchmarks\results\blockers-25404.jsonl
```

## Literal Sample Events

From live run against `target_app` (PID `25404`, threshold `20.0` ms, after 3x
`/health`, 3x `/work`, and 5x `/block`):

```json
{"duration_ms":51.812,"callback":"block","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":90,"timestamp":"2026-12-22T04:16:10.622992+00:00","thread_id":22616,"unwound":false}
{"duration_ms":51.971,"callback":"block","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":90,"timestamp":"2026-12-22T04:16:10.686664+00:00","thread_id":22616,"unwound":false}
{"duration_ms":51.594,"callback":"block","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":90,"timestamp":"2026-12-22T04:16:10.740257+00:00","thread_id":22616,"unwound":false}
{"duration_ms":51.328,"callback":"block","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":90,"timestamp":"2026-12-22T04:16:10.813347+00:00","thread_id":22616,"unwound":false}
{"duration_ms":51.058,"callback":"block","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":90,"timestamp":"2026-12-22T04:16:10.877165+00:00","thread_id":22616,"unwound":false}
```

`/health` and `/work` produced zero events.

## Measured Overhead

Sequential keep-alive HTTP requests (`httpx.Client`) against `target_app` on
Windows 11, Python 3.15.3 (with stdout drained so uvicorn access logging does
not block):

```text
=== /health (n=200) ===
  baseline: rps=655.1, mean=1.526ms, p95=1.851ms, total=0.305s
  detector: rps=637.0, mean=1.569ms, p95=1.965ms, total=0.314s
  diff:     mean=+0.043ms (+2.83%), rps=-2.75%
=== /work (n=30) ===
  baseline: rps=15.8, mean=63.320ms, p95=63.990ms, total=1.900s
  detector: rps=15.7, mean=63.652ms, p95=64.300ms, total=1.910s
  diff:     mean=+0.332ms (+0.52%), rps=-0.52%
```

## Limits

- **Detects slow event-loop callbacks (`Handle._run`), not cooperative stalls
  split across yields:** If a coroutine runs for 10 ms, awaits a future, and
  repeats 10 times, each individual `Handle._run` call is below the 20 ms
  threshold and no event is emitted even though total request latency is 100 ms.
- **Does not interrupt an infinite/hung callback:** Because duration is
  measured on `PY_RETURN` / `PY_UNWIND`, a callback that never returns will not
  emit an event until it exits or raises.
- **ASGI route attribution depends on `scope["endpoint"]`:** Without an ASGI
  `scope` dict (e.g., non-ASGI code or custom frameworks that do not populate
  `scope["endpoint"]`), a synchronous block inside an outer coroutine is
  attributed to the outer coroutine (for example `RequestResponseCycle.run_asgi`)
  rather than the inner blocking helper function.
- **Windows venv launcher PID:** `sys.remote_exec` must target the actual
  Python interpreter process PID, not the `.venv\Scripts\python.exe` launcher
  wrapper PID.
- **Remote execution timing:** `sys.remote_exec` runs at the target's next
  bytecode safe point. When a server is completely idle inside an OS I/O wait,
  injection takes effect once the next event (e.g., an HTTP request) wakes the
  loop.
- **Single `sys.monitoring` tool slot:** Each active detector occupies one of
  Python's 4 tool IDs (`PROFILER_ID` by default); if all tool IDs are already
  claimed, installation raises `BlockerDetectorError`.
