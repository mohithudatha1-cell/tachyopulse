# Mid-Review Event-Loop Blocker Detection Evidence

Generated: `2026-12-24T02:47:52.040804+00:00`

Each threshold test starts `target_app` fresh, attaches via the printed real Python PID,
hits `/block?duration_ms=50.0` 20 times, then hits `/health` 50 times and `/work` 50 times as negative controls.

## Summary Table

| Threshold (ms) | Expected `/block` | Found `/block` | `/block` duration min / mean / max (ms) | `/health` FP | `/work` FP | Other | Event file |
| ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |
| 20.0 | 20 | 20 | 50.825 / 51.479 / 57.7 | 0 | 0 | 0 | `benchmarks/results/mid-review-blockers-20ms.jsonl` (4196 bytes) |
| 100.0 | 0 | 0 | — | 0 | 0 | 0 | `benchmarks/results/mid-review-blockers-100ms.jsonl` (0 events; file not created by empty flush) |

## Exact Commands Used

```powershell
.\.venv\Scripts\python.exe scripts\blocker_evidence.py
```

Underlying per-threshold injection commands executed by the script:

- **20.0 ms** (target real PID `10048`): `D:\Projects\TachyonPulse-repo\.venv\Scripts\python.exe -m profiler 10048 --detect-blockers --block-threshold-ms 20.0 --blocker-output D:\Projects\TachyonPulse-repo\benchmarks\results\mid-review-blockers-20ms.jsonl`
- **100.0 ms** (target real PID `20804`): `D:\Projects\TachyonPulse-repo\.venv\Scripts\python.exe -m profiler 20804 --detect-blockers --block-threshold-ms 100.0 --blocker-output D:\Projects\TachyonPulse-repo\benchmarks\results\mid-review-blockers-100ms.jsonl`

## Notes

- On Windows inside a venv, `target_app` prints the real Python child PID; passing the venv launcher wrapper PID causes `sys.remote_exec` to fail with `Failed to find the PyRuntime section`.
- A 1.5s wait after the final HTTP request ensures the 0.5s background flush thread persists all buffered events before `target_app` is terminated.
- At threshold 100 ms, `/block` requests of 50 ms are below threshold so 0 events are expected.
