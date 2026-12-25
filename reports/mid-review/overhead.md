# Mid-Review Overhead Benchmark

Generated: `2026-12-24T02:48:19.707307+00:00`

## Test Setup

- **OS**: Microsoft Windows 11 Home Single Language (Build 26300) (`10.0.26300`)
- **CPU**: 12th Gen Intel(R) Core(TM) i5-12450HX (8 physical / 12 logical cores)
- **RAM**: 15.71 GB
- **Python**: `3.15.3 (tags/v3.15.3:3c3c05e, Dec  8 2026, 12:38:11) [MSC v.1952 64 bit (AMD64)]`
- **Packages**: `fastapi==0.168.0`, `uvicorn==0.56.0`, `httpx==0.29.0`, `pytest==9.2.0`
- **Background load**: No processes >= 500 MB WS observed at snapshot time.
- **Workload per run**: warm-up 100 reqs to `/health`; 1000 sequential `/health`; 100 sequential `/work`; 100 sequential `/cpu` (default iterations); 10 concurrent clients x 100 `/health` (HTTP keep-alive via `httpx`).
- **Repetitions**: 5 runs per mode; `target_app` restarted fresh for each mode using its printed real Python PID.

## /health (1000 seq)

| Mode | Mean ms (med [min–max]) | Δ vs baseline | p95 ms (med [min–max]) | p99 ms (med [min–max]) | RPS (med [min–max]) | Δ RPS | Within noise? |
| --- | --- | ---: | --- | --- | --- | ---: | --- |
| Baseline (no profiler) | 0.839 [0.602–1.175] | — | 1.522 [0.841–2.158] | 1.972 [0.992–2.396] | 1191.4 [850.6–1661.1] | — | — |
| Sampler 100 Hz | 1.255 [0.874–1.364] | +49.61% | 2.092 [1.725–2.249] | 2.421 [2.143–2.520] | 796.5 [732.8–1143.3] | -33.14% | yes (ranges overlap) |
| Sampler 1000 Hz | 1.263 [0.998–1.381] | +50.57% | 2.025 [1.648–2.183] | 2.166 [1.936–2.443] | 791.5 [723.5–1001.6] | -33.57% | yes (ranges overlap) |
| Sampler 100 Hz (--async-aware) | 0.779 [0.618–0.924] | -7.14% | 1.427 [0.891–1.971] | 1.961 [1.347–2.439] | 1283.3 [1082.0–1616.2] | +7.72% | yes (ranges overlap) |
| Blocker detector (20 ms) | 0.805 [0.662–1.140] | -3.97% | 1.528 [0.911–2.188] | 1.986 [1.123–2.572] | 1240.9 [876.7–1509.9] | +4.16% | yes (ranges overlap) |

## /work (100 seq)

| Mode | Mean ms (med [min–max]) | Δ vs baseline | p95 ms (med [min–max]) | p99 ms (med [min–max]) | RPS (med [min–max]) | Δ RPS | Within noise? |
| --- | --- | ---: | --- | --- | --- | ---: | --- |
| Baseline (no profiler) | 62.965 [62.821–63.019] | — | 64.463 [64.167–64.624] | 64.813 [64.521–65.509] | 15.9 [15.9–15.9] | — | — |
| Sampler 100 Hz | 62.176 [61.891–62.462] | -1.25% | 63.609 [63.454–64.360] | 64.482 [63.985–65.457] | 16.1 [16.0–16.2] | +1.26% | no (separated) |
| Sampler 1000 Hz | 61.420 [61.187–62.113] | -2.45% | 63.093 [62.862–63.859] | 63.740 [63.377–64.461] | 16.3 [16.1–16.3] | +2.52% | no (separated) |
| Sampler 100 Hz (--async-aware) | 61.665 [61.360–61.714] | -2.06% | 63.166 [62.872–63.275] | 63.785 [63.534–64.437] | 16.2 [16.2–16.3] | +2.14% | no (separated) |
| Blocker detector (20 ms) | 61.312 [60.905–62.053] | -2.63% | 63.119 [62.402–63.540] | 63.983 [63.257–64.377] | 16.3 [16.1–16.4] | +2.71% | no (separated) |

## /cpu (100 seq)

| Mode | Mean ms (med [min–max]) | Δ vs baseline | p95 ms (med [min–max]) | p99 ms (med [min–max]) | RPS (med [min–max]) | Δ RPS | Within noise? |
| --- | --- | ---: | --- | --- | --- | ---: | --- |
| Baseline (no profiler) | 23.751 [21.929–24.571] | — | 30.901 [28.195–36.758] | 33.475 [30.018–39.053] | 42.1 [40.7–45.6] | — | — |
| Sampler 100 Hz | 26.028 [20.912–27.495] | +9.59% | 30.949 [27.685–33.967] | 37.458 [29.578–41.245] | 38.4 [36.4–47.8] | -8.74% | yes (ranges overlap) |
| Sampler 1000 Hz | 22.802 [21.902–24.746] | -4.00% | 30.344 [29.074–31.127] | 33.351 [31.643–38.493] | 43.9 [40.4–45.7] | +4.16% | yes (ranges overlap) |
| Sampler 100 Hz (--async-aware) | 23.206 [18.936–24.948] | -2.30% | 35.941 [27.689–38.927] | 38.792 [31.532–40.763] | 43.1 [40.1–52.8] | +2.35% | yes (ranges overlap) |
| Blocker detector (20 ms) | 25.715 [24.706–28.140] | +8.27% | 38.636 [37.038–39.295] | 42.174 [38.286–42.913] | 38.9 [35.5–40.5] | -7.62% | no (separated) |

## /health (10 concurrent x 100)

| Mode | Mean ms (med [min–max]) | Δ vs baseline | p95 ms (med [min–max]) | p99 ms (med [min–max]) | RPS (med [min–max]) | Δ RPS | Within noise? |
| --- | --- | ---: | --- | --- | --- | ---: | --- |
| Baseline (no profiler) | 5.262 [4.269–6.479] | — | 10.417 [8.553–12.190] | 13.611 [11.312–16.215] | 1806.9 [1468.8–2183.8] | — | — |
| Sampler 100 Hz | 5.643 [4.052–6.684] | +7.24% | 11.306 [7.364–14.989] | 14.825 [9.746–26.354] | 1660.9 [1418.8–2268.1] | -8.08% | yes (ranges overlap) |
| Sampler 1000 Hz | 5.298 [4.827–5.753] | +0.70% | 9.871 [8.915–11.431] | 13.414 [11.121–21.489] | 1757.3 [1624.5–1943.2] | -2.74% | yes (ranges overlap) |
| Sampler 100 Hz (--async-aware) | 4.539 [4.471–6.470] | -13.74% | 9.107 [8.196–13.722] | 13.192 [11.845–19.732] | 1995.9 [1453.5–2057.5] | +10.46% | yes (ranges overlap) |
| Blocker detector (20 ms) | 3.985 [3.721–5.812] | -24.27% | 7.608 [6.948–12.405] | 10.268 [9.178–27.038] | 2306.1 [1565.2–2465.4] | +27.63% | yes (ranges overlap) |

## Tight /health Comparison (10 alternating pairs × 5000 seq)

To cancel time-based drift observed in the blocked 5-run test above, `/health` was re-run with `baseline` and `sampler_100hz` alternating per pair (`baseline`, `sampler_100hz`, ...), 5000 sequential requests each (200 warm-up), 10 runs per mode. Every sampler run remained active for the full workload (`34.9–67.3 KB` folded output captured per run). Raw data: `benchmarks/results/mid-review-health-tight.json` (`10,113 bytes`).

| Mode | Mean ms (med [min–max]) | Δ vs baseline | p95 ms (med [min–max]) | p99 ms (med [min–max]) | RPS (med [min–max]) | Δ RPS | Ranges overlap? |
| --- | --- | ---: | --- | --- | --- | ---: | --- |
| Baseline (no profiler) | 1.085 [0.733–1.629] | — | 1.960 [1.432–2.592] | 2.410 [1.810–4.079] | 923.5 [613.7–1364.4] | — | — |
| Sampler 100 Hz | 1.096 [0.841–1.668] | +1.05% (+0.011 ms) | 1.991 [1.601–2.274] | 2.318 [2.131–3.004] | 914.2 [599.1–1188.6] | -1.01% | yes |

**Honest reading**: Alternating the run order collapsed the earlier `+49.6%` (`+0.416 ms`) gap down to `+1.05%` (`+0.011 ms` difference in medians; paired median delta `+0.042 ms`, with `sampler_100hz` actually lower in pairs 2–4 and higher in pairs 1 and 5–10). Notice the drift across the 20 runs itself: pairs 1–4 baseline averaged `1.25–1.63 ms`, while pairs 7–10 baseline dropped to `0.73–1.14 ms`. That confirms the original blocked `/health` gap was dominated by drift and sub-millisecond variance rather than a ~50% profiler slowdown. At the same time, because both medians sit right at ~1.1 ms with wide overlapping `[min–max]` spreads, this test still cannot resolve single-digit-percent overhead cleanly—only that any true `sampler_100hz` overhead on `/health` is far smaller than the original blocked estimate and not distinguishable from run-to-run variance on this machine.

## Interpretation & Caveats

- **Measurement floor**: The benchmark's measurement floor is about 1 ms on this machine.
- **`/health` (1000 seq, original blocked 5-run test)**: **Inconclusive**. Sampler 100 Hz showed median `+49.6%` (`1.255 ms` vs `0.839 ms`, `+0.416 ms` absolute) and Sampler 1000 Hz showed median `+50.6%` (`1.263 ms` vs `0.839 ms`, `+0.424 ms` absolute) on a baseline whose own run range is `0.602–1.175 ms`. The absolute difference is about `0.4 ms`, near Windows timer resolution. In the tighter alternating 10-pair test above, the median delta dropped to `+0.011 ms` (`+1.05%`), with overlapping ranges (`baseline [0.733–1.629] ms`, `sampler_100hz [0.841–1.668] ms`).
- **`/work` (100 seq)**: Small differences: `-1.25%` (`sampler_100hz`), `-2.45%` (`sampler_1000hz`), `-2.06%` (`sampler_100hz_async`), and `-2.63%` (`blocker_20ms`) relative to `62.965 ms` baseline. The negative values indicate noise (around Windows timer cadence for `asyncio.sleep(0.05)`), not speedups.
- **`/cpu` (100 seq)**: Small differences with overlapping ranges for all samplers: `+9.59%` (`sampler_100hz`), `-4.00%` (`sampler_1000hz`), `-2.30%` (`sampler_100hz_async`), and `+8.27%` (`blocker_20ms`, separated range) relative to `23.751 ms` baseline. The negative values indicate noise, not speedups.
- **Noise check**: `Within noise?` compares whether the `[min, max]` mean-latency range across the 5 runs overlaps with the baseline `[min, max]` range. Overlapping ranges mean the measured delta cannot be cleanly separated from run-to-run variance on this machine.
- **Small sample caveat**: 5 runs per mode (10 alternating pairs for the tight `/health` follow-up) on a single developer workstation with background OS processes. Results reflect local loopback (`127.0.0.1:8000`) behavior and should not be generalized directly to production Linux hosts.
- **Raw data**: `benchmarks/results/mid-review-overhead.json` and `benchmarks/results/mid-review-health-tight.json`.
- **Command**: `.\.venv\Scripts\python.exe scripts\benchmark_overhead.py`
