# End-to-End PID Sampling Verification (Day 10)

This document records the end-to-end verification of TachyonPulse's external PID sampling workflow on Python 3.15.3 (Windows) with `target_app` and `python -m profiler` running as **separate OS processes**.

## What Was Run

All end-to-end checks live in [tests/test_e2e_sampling.py](../tests/test_e2e_sampling.py):

1. **Separate-process `.folded` capture + round-trip (`test_e2e_folded_sampling_and_round_trip`)**:
   - Started `uvicorn target_app.main:app` as a subprocess on a free local port.
   - Drove concurrent HTTP load against `/cpu?iterations=800000` and `/block?duration_ms=100`.
   - Ran `python -m profiler <pid> --duration 3.0 --output <tmp>/e2e.folded` as a separate subprocess.
   - Verified exit code `0`, non-empty `.folded` output containing `main.py:block` and `main.py:cpu` / `main.py:_cpu_burn`, and `/health` returning HTTP `200` after sampling.
   - Converted the real `.folded` output via `convert_raw()`, saved via `save_capture()`, reloaded via `load_capture()`, and verified exact equality (`loaded == capture`) with multi-frame stacks (`len(frames) > 1`) preserved.
2. **Separate-process `.jsonl` capture (`test_e2e_jsonl_sampling`)**:
   - Repeated the 3-second separate-process capture with `--output <tmp>/e2e.jsonl`.
   - Verified exit code `0`, non-empty `.jsonl` output containing `target_app/main.py` (`block` and `_cpu_burn`/`cpu`), and `/health` returning HTTP `200`.
3. **Failure-path tests**:
   - `test_e2e_target_killed_mid_sampling_clean_error`: killed target process ~0.6s into a 3s capture; verified `returncode == 0`, no `"Traceback"` in stdout/stderr, non-empty partial `.folded` file written, and fewer than `duration * rate` (`300`) samples captured.
   - `test_e2e_nonexistent_pid_exits_one`: passed nonexistent PID `99999999`; verified exit code `1`, `error:` on stderr, and no traceback.

## Literal Results

```text
tests/test_e2e_sampling.py::test_e2e_folded_sampling_and_round_trip PASSED [ 25%]
tests/test_e2e_sampling.py::test_e2e_jsonl_sampling PASSED               [ 50%]
tests/test_e2e_sampling.py::test_e2e_target_killed_mid_sampling_clean_error PASSED [ 75%]
tests/test_e2e_sampling.py::test_e2e_nonexistent_pid_exits_one PASSED    [100%]

4 passed in 10.49s
```

Round-trip check on the captured `.folded` fixture (`benchmarks/results/day9-raw.folded` -> `convert_raw()` -> `save_capture()` -> `load_capture()`):
```text
folded samples: 3 max_stack_depth: 37 equal: True
```

## Format Limits: `.jsonl` vs `.folded`

- **JSONL limitation**: Python 3.15.3's `JsonlCollector` emits frame-level aggregates (`type: "agg"`, `kind: "frame"`, `scope: "final"`), not full call stacks or per-sample timestamps/thread IDs. In the Day 9 3-second capture (`benchmarks/results/day9-raw.jsonl`), **300 raw samples (`samples_total: 295`) became 19 one-frame `Sample` records** (one per frame with `self > 0`), with `timestamp=None` and `thread_id=None`.
- **`.folded` is the stack source**: `CollapsedStackCollector` (`.folded`) preserves full root-to-leaf call stacks (e.g., `max_stack_depth: 37`) and OS `thread_id` (`tid:<id>`), though it still has no per-sample timestamps (`timestamp=None`).

## `Collector.collect()` Investigation Findings (Item 4)

A throwaway script subclassing `profiling.sampling.collector.Collector` and attaching to a live `target_app` via `SampleProfiler(pid, 10_000, True, blocking=False).sample(collector, duration_sec=0.5, async_aware=False)` produced:

```text
--- collect() call #1 ---
  timestamps_us: None <class 'NoneType'>
  stack_frames type: <class 'list'> len: 1
  stack_frames[0] type: <class '_remote_debugging.InterpreterInfo'> attrs: ['count', 'index', 'interpreter_id', 'n_fields', 'n_sequence_fields', 'n_unnamed_fields', 'threads']
    threads[0] type: <class '_remote_debugging.ThreadInfo'> attrs: ['count', 'frame_info', 'index', 'n_fields', 'n_sequence_fields', 'n_unnamed_fields', 'status', 'thread_id']
      thread.thread_id: 21588
      thread.status: 37
        frame_info[0] type: <class '_remote_debugging.FrameInfo'> attrs: ['count', 'filename', 'funcname', 'index', 'location', 'n_fields', 'n_sequence_fields', 'n_unnamed_fields', 'opcode']
        frame_info[0] repr: _remote_debugging.FrameInfo(filename='D:\\Projects\\TachyonPulse-repo\\target_app\\main.py', location=_remote_debugging.LocationInfo(lineno=43, end_lineno=43, col_offset=22, end_col_offset=27), funcname='_cpu_burn', opcode=None)
Captured 50 samples in 0.50 seconds
Sample rate: 99.94 samples/sec
Error rate: 0.00
TOTAL collect() calls: 50
```

Key takeaways:
- `timestamps_us` is `None`: `SampleProfiler.sample()` calls `collector.collect(stack_frames)` without passing timestamps in non-aggregating mode.
- `thread_id` is available per sample on `_remote_debugging.ThreadInfo.thread_id` (e.g., `21588`).
- Each frame (`_remote_debugging.FrameInfo`) provides `filename`, `funcname`, `location` (`lineno`, `end_lineno`, `col_offset`, `end_col_offset`), and `opcode`.
- **Untested idea**: A custom `Collector` subclass could record its own receipt timestamp (e.g., `time.monotonic()` or `time.time()`) inside `collect()`, though this has not been implemented or tested yet.

## Meaning of `"Error rate"` in Sampler Output

In Python 3.15.3's `SampleProfiler.sample()`, `Error rate` is `(errors / num_samples) * 100`, where `errors` counts sample attempts that raised `(RuntimeError, UnicodeDecodeError, MemoryError, OSError)` while reading remote process frames.

## Known Behavior

When the target process dies mid-sampling, Python 3.15's `SampleProfiler.sample()` catches `ProcessLookupError`, stops the sampling loop early, and returns normally; our CLI then exports the partial capture and exits `0` with no warning.

**Planned fix (Day 11)**: print a stderr warning when the capture ended before `--duration`.

## Async-Aware Status

`--async-aware` is accepted by `python -m profiler` and forwarded to `SampleProfiler.sample(..., async_aware=...)`, but async coroutine stack attribution is **not yet verified**; this is scheduled for **Day 11** (`feat: add async-aware coroutine stack reconstruction`).
