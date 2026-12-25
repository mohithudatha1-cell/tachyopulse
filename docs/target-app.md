# Target App (`target_app`)

A standalone FastAPI + `asyncio` workload used as the external profiling target for TachyonPulse. It contains no profiler hooks or instrumentation.

## Running the server

From the repository root with the Python 3.15 virtual environment active:

```powershell
python -m target_app.run
```

On startup, the process prints its PID and starts `uvicorn` on `http://127.0.0.1:8000`:

```text
Starting target_app (PID: <pid>)
INFO:     Started server process [<pid>]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

## Endpoints

### `GET /health`

Returns a simple health-check payload.

Expected output:

```json
{"status":"ok"}
```

### `GET /work`

Runs non-blocking async work (`await asyncio.sleep(0.05)` plus a small data transform) and returns the computed result along with `elapsed_ms`.

Expected output:

```json
{"result":{"count":100,"checksum":328350},"elapsed_ms":51.23}
```

(`elapsed_ms` varies slightly per request.)

### `GET /cpu`

Runs a deterministic, pure-Python CPU-bound loop to simulate a controlled CPU spike.

- Query parameter: `iterations` (`int`, `1` to `5000000`)
- Default: `TARGET_CPU_ITERATIONS` environment variable (clamped to `1..5000000`), or `200000` if unset.

Expected output:

```json
{"iterations":200000,"checksum":943564,"elapsed_ms":14.52}
```

### `GET /block`

Intentionally blocks the `asyncio` event loop using `time.sleep()` so event-loop blocker detection can be tested without modifying `target_app` later.

- Query parameter: `duration_ms` (`float`, `1.0` to `1000.0`)
- Default: `TARGET_BLOCK_MS` environment variable (clamped to `1.0..1000.0`), or `50.0` if unset.

Expected output:

```json
{"blocked_ms":50.0,"elapsed_ms":50.41}
```

## Running tests

From the repository root with the Python 3.15 `.venv` active (or calling the `.venv` executable directly):

```powershell
.\.venv\Scripts\pytest.exe -q
```

## Expected behavior and limitations

- **Single-process workload**: `target_app` runs as a single `uvicorn` process (`127.0.0.1:8000`) with no profiler hooks or instrumentation embedded in the app source.
- **Timing varies by machine**: `elapsed_ms` for `/work`, `/cpu`, and `/block` depends on host CPU speed, OS timer resolution, and background load.
- **Intentional event-loop blocking**: `/block` calls `time.sleep()` directly inside an `async def` handler, which freezes the single `asyncio` event loop for the requested `duration_ms` (50 ms by default). During that interval, concurrent requests to the same process wait until the sleep finishes.
- **Environment defaults are read at import time**: `TARGET_CPU_ITERATIONS` and `TARGET_BLOCK_MS` are evaluated when `target_app.main` is imported and clamped to `1..5000000` and `1.0..1000.0` respectively; out-of-range query parameters return HTTP `422`.
