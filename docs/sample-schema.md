# TachyonPulse Normalized Sample Schema (`v1.1`)

This document defines the versioned, normalized profiling sample format implemented in [`profiler/schema.py`](../profiler/schema.py) and populated from raw Python 3.15 `profiling.sampling` outputs via [`profiler/convert.py`](../profiler/convert.py).

## Wire Format (JSON Lines)

Normalized captures are stored as UTF-8 JSON Lines (`.jsonl`):

- **Line 1 (`type: "header"`)**: Capture-level metadata.
- **Lines 2..N (`type: "sample"`)**: One `Sample` record per line. An empty capture contains only the header line.

## Fields

### `Capture` (Header Line)

| Field | Type | Units | Nullable | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `type` | `str` | — | No | Must be `"header"` in JSONL wire format. |
| `schema_version` | `str` | semver-like string | No | Currently `"1.1"` (`"1.0"` is also accepted by `load_capture()`). Unknown versions are rejected. |
| `python_version` | `str \| null` | — | Yes | Target Python version (e.g. `"3.15.3"`), or `null` if unknown from raw input. |
| `pid` | `int \| null` | OS process ID | Yes | Positive integer (`> 0`), or `null` if not provided. |
| `rate_hz` | `int \| null` | Hz (samples/sec) | Yes | Positive integer (`> 0`), or `null` if not provided. |
| `duration_s` | `float \| null` | seconds | Yes | Finite number `>= 0.0`, or `null` if not provided. |
| `async_aware` | `bool` | — | No | `true` if async task/coroutine attribution was enabled; defaults to `false`. |
| `start_time` | `str \| null` | ISO-8601 UTC | Yes | Valid ISO-8601 timestamp string (e.g. `"2026-12-18T04:22:00Z"`), or `null`. |
| `samples` | `tuple[Sample, ...]` | — | No | In-memory sequence of `Sample` objects (may be empty `()`). |

### `Sample` (Sample Lines)

| Field | Type | Units | Nullable | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `type` | `str` | — | No | Must be `"sample"` in JSONL wire format. |
| `timestamp` | `float \| null` | seconds | Yes | Finite number `>= 0.0` if available, else `null`. |
| `pid` | `int \| null` | OS process ID | Yes | Positive integer (`> 0`), or `null`. |
| `thread_id` | `int \| null` | OS thread ID | Yes | Non-negative integer (`>= 0`), or `null`. |
| `task_id` | `str \| null` | asyncio task name | Yes | Added in `v1.1`: task name from `<task>:<name>:0` in async-aware `.folded` output, or `null`. |
| `is_async` | `bool` | — | No | Added in `v1.1`: `true` only when real output includes `<task>:` attribution; defaults to `false`. |
| `frames` | `list[Frame]` | — | No | Non-empty list ordered **root-to-leaf** (outermost caller first, leaf frame last). |
| `weight` | `int` | sample count | No | Integer `>= 1` representing how many times this sample/stack occurred. |

### `Frame`

| Field | Type | Units | Nullable | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `file` | `str` | file path / module | No | Non-empty string (full path from `JsonlCollector` or filename/module from `.folded`). |
| `function` | `str` | symbol name | No | Non-empty function or frame name (e.g. `"_cpu_burn"`, `"<module>"`). |
| `line` | `int` | 1-based line | No | Integer `>= -1`. Tachyon emits `-1` for native/synthetic frames without a Python source line. |

## Example

```json
{"type":"header","schema_version":"1.0","python_version":"3.15.3","pid":25436,"rate_hz":100,"duration_s":3.0,"async_aware":false,"start_time":"2026-12-18T04:22:00Z"}
{"type":"sample","timestamp":null,"pid":25436,"thread_id":23048,"frames":[{"file":"target_app/main.py","function":"cpu","line":81},{"file":"target_app/main.py","function":"_cpu_burn","line":43}],"weight":51}
```

## Versioning Rules

- `SCHEMA_VERSION` is `"1.0"`.
- `load_capture()` validates `schema_version` against `SUPPORTED_SCHEMA_VERSIONS` and raises `SchemaValidationError` on any unknown or missing version.
- Additive, backward-compatible optional fields increment the minor version; breaking structural or semantic changes increment the major version.

## Known Limits (Observed on Python 3.15.3 Tachyon)

1. **`JsonlCollector` (`.jsonl`) has no per-sample timestamp, no `thread_id`, and no `pid`**:
   Observed `JsonlCollector` output in Python 3.15.3 emits 5 record types:
   - `meta` (`type`, `v`, `run_id`, `sample_interval_usec`)
   - `string_table` (`type`, `v`, `run_id`, `strings`: `{str_id, value}`)
   - `frame_table` (`type`, `v`, `run_id`, `frames`: `{frame_id, path_str_id, func_str_id, line, ...}`)
   - `agg` (`type`, `v`, `run_id`, `kind: "frame"`, `scope: "final"`, `samples_total`, `entries`: `{frame_id, self, cumulative}`)
   - `end` (`type`, `v`, `run_id`, `samples_total`)

   Because `JsonlCollector` outputs **frame-level aggregation (`kind: "frame"`)** rather than individual timestamped stack events, `convert_jsonl()`:
   - Sets `Sample.timestamp = None` and `Sample.thread_id = None` (unless supplied externally, `pid`, `duration_s`, `start_time`, and `python_version` are also `None`).
   - Derives `rate_hz` from `meta.sample_interval_usec` (`round(1_000_000 / sample_interval_usec)`).
   - Converts each `agg` entry with `self > 0` into a single-frame `Sample(frames=(frame,), weight=self)`, preserving the exact `samples_total` sum without inventing call paths or timestamps.

2. **`CollapsedStackCollector` (`.folded`) has no timestamps or capture metadata**:
   Observed `.folded` lines have the form `tid:<thread_id>;<file>:<func>:<line>;... <count>`.
   - `convert_folded()` extracts `thread_id` (when `tid:<int>` is present), root-to-leaf `frames`, and `weight`.
   - `Sample.timestamp` is always `None`; `pid`, `rate_hz`, `duration_s`, `start_time`, and `python_version` are `None` unless passed explicitly to `convert_folded()`.
