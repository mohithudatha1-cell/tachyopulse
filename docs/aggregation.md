# Folded Stack Aggregation

`profiler/aggregate.py` (CLI: `python -m profiler.aggregate`) merges one or more `.folded` files and/or normalized Capture JSONL files (schema `1.0` and `1.1`) into a single deterministic folded-stack profile.

The existing live-attach CLI (`python -m profiler <pid>`) is unchanged.

## Accepted Inputs

- **`.folded` files**: One stack per line formatted as `<frame1>;<frame2>;... <count>`, where `<count>` is a positive integer. Both CRLF and LF inputs are accepted.
- **Normalized Capture `.jsonl` files**: Files with a `type="header"` line and `schema_version` in `{"1.0", "1.1"}` written by `profiler.schema.save_capture`.
- **Rejected input**: Raw Tachyon collector `.jsonl` files (lines starting with `type="meta"`, `string_table`, `frame_table`, `agg`, or `end`) contain aggregated frame counts without full call stacks and are rejected with an error directing you to use `.folded` output instead.

## Aggregation & Determinism Rules

1. **Merge & sum**: Identical stack strings (after any requested normalization) are merged and their counts are summed.
2. **Totals invariant**: `output_total + dropped_min_count_total == input_total` (excluding malformed lines skipped and reported on stderr).
3. **Ordering rule**: Output lines are sorted ascending by stack string using Python `str` lexicographical (Unicode code-point) order: `sorted(counts.keys())`.
4. **Byte-exact formatting**: Output is always UTF-8 with `\n` (LF) newlines only and a single trailing `\n` for non-empty output (empty input produces `""`), regardless of OS or input file order/splitting.
5. **Async task format**: `capture_to_folded(capture)` emits `<task>:Task-N:0` frames so the dashboard parser recognizes them directly.

## CLI Options

| Flag | Description |
| --- | --- |
| `inputs` | One or more `.folded` or normalized Capture `.jsonl` paths. |
| `-o`, `--output PATH` | Write output to `PATH` (UTF-8 LF). Defaults to stdout. |
| `--drop-thread-ids` | Remove leading `tid:N` frames and merge identical stacks across threads. |
| `--normalize-tasks` | Replace `<task>:Task-N:0` frames with `<task>:Task:0` and merge. |
| `--min-count N` | Drop merged stacks with total count strictly less than `N` and report the dropped total to stderr. |
| `--top N` | Print the top `N` stacks by count (descending, tie-broken by stack string ascending) to stderr. |
| `--strict` | Exit non-zero (code `1`) if any malformed lines are encountered. Without `--strict`, malformed lines are skipped, counted, printed to stderr, and exit code is `0`. |

## Examples (Real Data)

Aggregate `benchmarks/results/day8-raw.folded` deterministically to a file:

```powershell
.\.venv\Scripts\python.exe -m profiler.aggregate benchmarks\results\day8-raw.folded -o out.folded --top 3
```

Merge sync and async captures while normalizing asyncio task IDs:

```powershell
.\.venv\Scripts\python.exe -m profiler.aggregate benchmarks\results\day8-raw.folded benchmarks\results\day11-async.folded --normalize-tasks --min-count 5 -o merged.folded
```

Raw Tachyon JSONL is rejected cleanly:

```powershell
.\.venv\Scripts\python.exe -m profiler.aggregate benchmarks\results\day9-raw.jsonl
# error: Raw Tachyon JSONL input (benchmarks\results\day9-raw.jsonl) contains no full call stacks and cannot be aggregated. Re-run the sampler with folded output (.folded) or convert to a normalized Capture file.
```

## Limits

- Folded stacks discard per-sample timestamps, so aggregated profiles cannot produce time-series flamecharts.
- `--normalize-tasks` matches `<task>:Task-N:0` tokens specifically; custom task names are left untouched.
- Input files are aggregated in memory as a `dict[str, int]` mapping unique stack strings to counts.
- Tested on Windows 11 with Python 3.15; cross-platform behavior relies on standard-library UTF-8 and explicit `newline="\n"`.
