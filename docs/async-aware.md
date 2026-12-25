# Async-Aware Coroutine Stack Reconstruction (Day 11)

TachyonPulse supports async task/coroutine stack attribution via `--async-aware` (and `--async-mode {running,all}`, defaulting to `"all"`).

## How It Works

In Python 3.15's `profiling.sampling.sample.SampleProfiler._get_stack_trace()`, the `async_aware` parameter does **not** accept a boolean `True`; it checks string values:

- `async_aware == "all"` -> `self.unwinder.get_all_awaited_by()` (reconstructs await chains for all asyncio tasks, including suspended/sleeping tasks).
- `async_aware == "running"` -> `self.unwinder.get_async_stack_trace()` (reconstructs only the currently running asyncio task).
- Any other value (`False` or `None`) -> `self.unwinder.get_stack_trace()` (OS thread stacks only).

[`profiler/sampler.py`](../profiler/sampler.py) translates `async_aware=True` + `async_mode` (`"running"` or `"all"`) into the string argument expected by `SampleProfiler.sample()`.

## Which API Data It Uses

- **`.folded` (`CollapsedStackCollector`)**: Emits `tid:<thread_id>;<task>:<task_name>:0;<root_frame>;...;<leaf_frame> <weight>`.
  [`profiler/convert.py`](../profiler/convert.py) (`convert_folded()`) detects the `<task>:<task_name>:<line>` prefix and sets `Sample.task_id = "<task_name>"` and `Sample.is_async = True` (leaving `is_async = False` and `task_id = None` when no `<task>:` token is present).
- **Schema (`v1.1`)**: [`profiler/schema.py`](../profiler/schema.py) bumps `SCHEMA_VERSION` to `"1.1"` to include `Sample.task_id` (`str | None`) and `Sample.is_async` (`bool`), while keeping `"1.0"` in `SUPPORTED_SCHEMA_VERSIONS` for backward-compatible loading.

## Literal Sample Output (`GET /chain`)

Comparing a 2-second capture of `target_app` serving `GET /chain?depth=4&duration_ms=120`:

- **Without `--async-aware`**: `4` total folded lines, `0` lines containing `_chain_` (OS thread stacks only show the event loop polling).
- **With `--async-aware`** (`async_mode="all"`): `31` total folded lines, `14` lines containing `_chain_`:

```text
tid:9204;<task>:Task-58:0;h11_impl.py:RequestResponseCycle.run_asgi:415;...;routing.py:run_endpoint_function:388;main.py:chain:130;main.py:_chain_outer:120;main.py:_chain_middle:114;main.py:_chain_inner:107;main.py:_chain_inner:108;tasks.py:sleep:732 14
```

## Limits

- `JsonlCollector` (`.jsonl`) still emits frame-level aggregates (`kind: "frame"`) without `<task>:` attribution or full call stacks; `.folded` remains the source for reconstructed async await chains.
- When `async_aware=True` is used on a synchronous Python process with no asyncio event loop, `SampleProfiler` exits `0` but produces `0` bytes (`Error rate: 100.00`) because no asyncio tasks exist.
- **Early-exit warning**: If the target process exits before `--duration` elapses, `SampleProfiler.sample()` stops early and exports the partial capture; `python -m profiler` prints a `warning:` to `stderr` with the actual duration reached and exits `0`.
