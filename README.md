# TachyonPulse

### Zero-Overhead Production Async & Thread Profiler

TachyonPulse is a Python profiling and observability tool designed to investigate performance bottlenecks in running Python services, especially applications combining asyncio and multi-threading.

## Project Overview

The goal is to attach to running Python processes, collect thread and asynchronous task stack samples, detect event-loop blockers, compare profiling snapshots, and visualize performance through a live APM dashboard.

## Core Modules

1. **External Sampler Engine**
   - Attach to running Python processes using their PID.
   - Capture OS thread stacks and asyncio task information.

2. **Event-Loop Blocker Detector**
   - Use sys.monitoring.
   - Identify coroutines that block the event loop beyond a configurable threshold.

3. **Differential Flamegraph Compiler**
   - Aggregate stack samples.
   - Compare profiling snapshots.
   - Highlight performance regressions.

4. **Live APM Dashboard**
   - React-based dashboard with D3 flamegraphs.
   - Real-time updates through WebSockets.
   - Display profiling results and hung-process thread dumps.

## Technology Stack

- Python 3.15 and Tachyon profiler
- sys.monitoring
- FastAPI and asyncio
- Rust (for performance-critical components)
- React
- D3-Flamegraph
- WebSockets

## Development Status

Updated to match committed evidence only (through Day 14, commit `feed266`).

- **Done (backed by commits/reports):**
  - Target FastAPI/asyncio workload & stress routes (`6a24fe0`, `93fe6fd`, `28f94b9`)
  - Tachyon profiler capability probe & live PID attach verification (`791c96a`, `c50bfe8`)
  - External sampler engine, CLI validation, normalized schema, E2E sampling, and async-aware stack reconstruction (`20e5540`, `57dc9d8`, `3b1176f`, `c1c0d40`, `04e2509`)
  - Event-loop blocker detector using `sys.monitoring` (`c7a6b81`) and evidence in [reports/mid-review/blocker-evidence.md](reports/mid-review/blocker-evidence.md) (`a9f07c3`)
  - Static folded-stack flamegraph UI, bundled real sample, blocker events panel, and 6 screenshots in `reports/mid-review/screenshots/` (`03c476c`, `9959fc0`, `feed266`)
  - Mid-review overhead benchmark in [reports/mid-review/overhead.md](reports/mid-review/overhead.md) (`a9f07c3`)
- **Pending:**
  - Folded-stack aggregation pipeline (Day 15)
  - Differential flamegraph compiler (Python + Rust)
  - Live WebSocket streaming, 2 s refresh, search, hung-process thread dumps, and HTML report export

### Known Limits

- **Windows only:** All benchmarks, sampling captures, and blocker injections have been verified on Windows 11 only; Linux/macOS behavior is unverified (see [reports/mid-review/README.md](reports/mid-review/README.md)).
- **No per-sample timestamps:** `.folded` stack files aggregate call counts without per-sample timestamps.
- **Real child PID required on Windows:** When running `target_app` inside `.venv`, pass the real Python PID printed by `target_app` rather than the venv launcher wrapper PID.

### Running Tests

> **Note:** Port `8000` must be free before running tests (`tests/test_blocker.py` communicates with `target_app` on `127.0.0.1:8000`).

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd dashboard; npm test
```

## Project Roadmap

- Week 1: PID attachment engine and target workload simulator.
- Week 2: Async-aware stack walking and flamegraph UI.
- Week 3: Differential profiling and live WebSocket streaming.
- Week 4: Hung-process snapshots, alerts, filtering and HTML reports.

---

**Project:** TachyonPulse
**Organization:** Infotact Solutions
