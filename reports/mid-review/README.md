# TachyonPulse Mid-Review Evidence Index

All measurements and artifacts below were captured locally on this machine and are backed by saved files in this repository.

## Evidence Artifacts

| Artifact | Path | Description |
| --- | --- | --- |
| Overhead report | [overhead.md](overhead.md) | 5 modes × 5 runs latency & RPS tables with median, min–max, % delta vs baseline, and range-overlap noise check |
| Overhead raw data | `../../benchmarks/results/mid-review-overhead.json` (38,325 bytes) | Full per-run measurements, environment snapshot, and summary statistics |
| Tight `/health` raw data | `../../benchmarks/results/mid-review-health-tight.json` (10,113 bytes) | 10 alternating pairs (`baseline` vs `sampler_100hz`), 5000 seq `/health` reqs each |
| Blocker evidence report | [blocker-evidence.md](blocker-evidence.md) | 20 ms and 100 ms threshold tests with `/block`, `/health`, and `/work` negative controls |
| Blocker events (20 ms) | `../../benchmarks/results/mid-review-blockers-20ms.jsonl` (4,196 bytes) | 20/20 detected `/block` events (`50.825 / 51.479 / 57.7` ms), 0 false positives |
| Blocker events (100 ms) | `../../benchmarks/results/mid-review-blockers-100ms.jsonl` (not written — 0 bytes / 0 events) | 0 events detected (50 ms `/block` calls are below 100 ms threshold), 0 false positives; `BlockerDetector.flush()` skips creating a file when the buffer is empty |
| Dashboard screenshots | `screenshots/` | Captured in the frontend polish commit (Part B) |

## Key Measured Results

### Overhead (5 runs per mode, loopback `127.0.0.1:8000`)

The benchmark's measurement floor is about 1 ms on this machine.

- **`/health` (1000 seq)**: **Inconclusive**. Median `+49.6%` (`1.255 ms`, `+0.416 ms` absolute) at 100 Hz and `+50.6%` (`1.263 ms`, `+0.424 ms` absolute) at 1000 Hz in mean latency on a baseline of `0.839 ms` whose own run range is `0.602–1.175 ms`; the absolute difference is about `0.4 ms`, near Windows timer resolution. Sampler 100 Hz `--async-aware` measured `0.779 ms (-7.14%)` and blocker detector 20 ms measured `0.805 ms (-3.97%)` (negative values indicate noise, not speedups).
- **`/health` tight follow-up (10 alternating pairs × 5000 seq)**: Baseline median mean `1.085 ms [0.733–1.629]`, `sampler_100hz` `1.096 ms [0.841–1.668]` (`+1.05%`, `+0.011 ms` absolute; paired median delta `+0.042 ms`; ranges overlap). Alternating run order eliminated the earlier block drift.
- **`/work` (100 seq)**: Small differences relative to `62.965 ms` baseline (`[62.821–63.019]`): `-1.25%` (`sampler_100hz`), `-2.45%` (`sampler_1000hz`), `-2.06%` (`sampler_100hz_async`), and `-2.63%` (`blocker_20ms`). Negative values indicate noise (around Windows timer cadence for `asyncio.sleep(0.05)`), not speedups.
- **`/cpu` (100 seq)**: Small differences relative to `23.751 ms` baseline (`[21.929–24.571]`): `+9.59%` (`sampler_100hz`), `-4.00%` (`sampler_1000hz`), `-2.30%` (`sampler_100hz_async`), and `+8.27%` (`blocker_20ms`, `[24.706–28.140]`, separated range). Negative values indicate noise, not speedups.
- **`/health` (10 concurrent × 100)**: Baseline median `5.262 ms [4.269–6.479]` / `1806.9 rps`. All attached modes overlapped baseline's `[min, max]` range (`-24.27%` to `+7.24%`; negative values indicate noise, not speedups).

### Blocker Detection

- **20.0 ms threshold**: 20/20 `/block?duration_ms=50.0` events detected (`min=50.825 ms`, `mean=51.479 ms`, `max=57.7 ms`); 0/50 false positives on `/health`; 0/50 false positives on `/work`.
- **100.0 ms threshold**: 0/20 `/block?duration_ms=50.0` events detected (expected: 0); 0/50 false positives on `/health`; 0/50 false positives on `/work`.

## Environment

- **OS**: Microsoft Windows 11 Home Single Language (Build 26300, `10.0.26300`)
- **CPU**: 12th Gen Intel(R) Core(TM) i5-12450HX (8 physical / 12 logical cores)
- **RAM**: 15.71 GB
- **Python**: `3.15.3 (tags/v3.15.3:3c3c05e, Dec  8 2026, 12:38:11) [MSC v.1952 64 bit (AMD64)]`
- **Packages**: `fastapi==0.168.0`, `uvicorn==0.56.0`, `httpx==0.29.0`, `pytest==9.2.0`
- **Background load snapshot**: No processes >= 500 MB WS observed at benchmark start.

## Exact Reproduction Commands

```powershell
# Verify Python 3.15
py -3.15 --version

# Run overhead benchmark (writes JSON + overhead.md)
.\.venv\Scripts\python.exe scripts\benchmark_overhead.py

# Run blocker evidence (writes JSONL files + blocker-evidence.md)
.\.venv\Scripts\python.exe scripts\blocker_evidence.py

# Run unit/integration tests
.\.venv\Scripts\python.exe -m pytest -q
```

## Known Limitations

- **`sys.remote_exec` real-PID requirement**: On Windows inside a `.venv`, launching `target_app` spawns a venv launcher wrapper process and a child Python process. Passing the wrapper PID causes `sys.remote_exec` to fail with `Failed to find the PyRuntime section`. Users must pass the real Python PID printed by `target_app` (the CLI now prints a clear hint when this error occurs).
- **Windows-only verification**: All benchmarks, sampling captures, and blocker injections were executed on Windows 11. Linux/macOS behavior (`ptrace`, permissions, timer resolution) has not been verified in this repo.
- **Single-process target**: `target_app` runs as a single Uvicorn worker process. Multi-worker deployments are not tested.
- **Folded output has no timestamps**: `.folded` stack files aggregate call counts without per-sample timestamps, so the dashboard cannot show time-series flamecharts from `.folded` input alone.
- **Small sample caveats**: 5 repetitions per mode on a single developer laptop over loopback (`127.0.0.1:8000`) exhibit substantial run-to-run variance on sub-millisecond endpoints (`/health`), so overlapping ranges should not be over-interpreted as speedups or regressions.

## Open Items

- Verify `sampler` and `sys.remote_exec` blocker injection on Linux (CI or container) to confirm non-Windows behavior.
- Add timestamp-preserving aggregation / live streaming support (beyond the static mid-review scope).
- Investigate the +8.27% median latency difference observed on `/cpu` with the 20 ms blocker detector attached across a larger repetition count (e.g., 20+ runs) with controlled CPU affinity.
- Complete Day 15 folded-stack aggregation pipeline (`feat: aggregate samples into folded stack profiles`).
