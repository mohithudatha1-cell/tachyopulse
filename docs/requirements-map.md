# TachyonPulse — Requirements Map (updated Day 15, 25 Dec 2026)

Source: TachyonPulse Build Plan (uploaded file). Status values reflect **committed evidence only** (commit hashes or report files). Anything without committed evidence remains **Pending**.

## Four required modules

| Module | Required behaviour (from plan) | Schedule day(s) | Status | Evidence |
|---|---|---|---|---|
| A — External Sampler Engine | Attach to live PID; capture OS thread stacks and asyncio task info; no target pause; CLI with PID and options; async-aware reconstruction (Week 2) | Days 6–8, 10, 11 | **Done** | `20e5540`, `57dc9d8`, `c1c0d40`, `04e2509`, `docs/async-aware.md`, `docs/e2e-verification.md` |
| B — Event-Loop Blocker Detector | `sys.monitoring`; configurable threshold (20 ms example); report coroutine and duration; detect hidden 50 ms `time.sleep()` without target code changes | Days 12, 19 | **Done** | `c7a6b81`, `a9f07c3`, `docs/blocker-detection.md`, `reports/mid-review/blocker-evidence.md` |
| C — Differential Flamegraph Compiler | Aggregate samples; folded-stack output; compare two snapshots; identify CPU regressions/improvements; Python and Rust; documented I/O format | Days 15, 16 | **Pending** | — |
| D — Live APM Dashboard | React; D3 flamegraph; static folded profiles; WebSocket stream; 2-second refresh; search; blocker alerts; hung-process dumps; HTML export | Days 13, 17–20 | **Partial** (static folded-stack flamegraph + blocker events panel done; WebSocket stream, 2 s refresh, search, hung-process dumps, and HTML export pending) | `03c476c`, `9959fc0`, `feed266`, `docs/dashboard.md`, `reports/mid-review/screenshots/` |

## Supporting work

| Area | Requirement | Schedule day(s) | Status | Evidence |
|---|---|---|---|---|
| Target workload | FastAPI + asyncio app with health endpoint, CPU/memory routes, 50 ms blocking route; separate from profiler | Days 3–5 | **Done** | `6a24fe0`, `93fe6fd`, `28f94b9` |
| Project scaffold | Folders, `.gitignore`, `pyproject.toml`, setup notes | Day 2 | **Done** | `b8e526a`, `docs/setup.md` |
| Runtime compatibility & probe | Python 3.15 & live PID attach verification, Tachyon profiler capability probe | Days 1, 5 | **Done** | `1160ca0`, `791c96a`, `c50bfe8`, `docs/compatibility-audit.md`, `docs/tachyon-capability.md` |
| Sample format | Documented schema with save/load; synthetic fixtures for unit tests only | Day 9 | **Done** | `3b1176f`, `docs/sample-schema.md` |
| Mid-review evidence | Attached vs detached overhead benchmark, blocker detection proof, flamegraph, screenshots | Day 14; due 27–30 Dec | **Done** | `a9f07c3`, `feed266`, `reports/mid-review/README.md`, `reports/mid-review/overhead.md`, `reports/mid-review/blocker-evidence.md`, `reports/mid-review/screenshots/` |
| Final evidence | README, test summary, benchmark data, limitations, HTML report | Day 20 | **Pending** | — |

## Known limits

- **Windows only:** All benchmarks, sampling captures, and blocker injections were executed on Windows 11; Linux/macOS behavior is unverified (`reports/mid-review/README.md`).
- **No per-sample timestamps:** `.folded` stack files aggregate call counts without per-sample timestamps.
- **Real child PID requirement on Windows:** Passing the `.venv` launcher wrapper PID fails `sys.remote_exec`; pass the real Python PID printed by `target_app`.

## Testing note

- **Port `8000` must be free** before running tests (`tests/test_blocker.py` communicates with `target_app` on `127.0.0.1:8000`).

## Acceptance constraints from the plan

- Target app and profiler stay separate; no profiler hooks inserted into target source.
- No silent substitution of Tachyon, `sys.monitoring`, or the required Python version.
- No claimed performance numbers without measured data.
- One genuine commit per calendar day; no empty commits, no backdating.
