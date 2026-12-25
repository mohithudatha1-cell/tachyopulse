# Tachyon Capability Probe

## Summary
- **Python:** 3.15.3 (`3.15.3 (tags/v3.15.3:3c3c05e, Dec  8 2026, 12:38:11) [MSC v.1952 64 bit (AMD64)]`)
- **OS:** Windows-11-10.0.26300-SP0
- **Tachyon (`profiling.sampling`) importable:** yes
- **Tachyon `sample` module importable:** yes
- **CLI subcommands:** run, attach, dump, replay
- **Sample entry points:** SampleProfiler, dump_stack, sample, sample_live
- **`sys.monitoring` available:** yes (20 events)
- **External PID attach supported on this OS:** `untested`

## Literal Probe Output

```json
{
  "python": {
    "version": "3.15.3",
    "full_version": "3.15.3 (tags/v3.15.3:3c3c05e, Dec  8 2026, 12:38:11) [MSC v.1952 64 bit (AMD64)]",
    "implementation": "CPython",
    "executable": "D:\\Projects\\TachyonPulse-repo\\.venv\\Scripts\\python.exe"
  },
  "os": {
    "system": "Windows",
    "release": "11",
    "version": "10.0.26300",
    "machine": "AMD64",
    "platform": "Windows-11-10.0.26300-SP0"
  },
  "tachyon": {
    "module": "profiling.sampling",
    "importable": true,
    "module_file": "C:\\Users\\SUMIT\\AppData\\Local\\Python\\pythoncore-3.15-64\\Lib\\profiling\\sampling\\__init__.py",
    "top_level_exports": [
      "Collector",
      "PstatsCollector",
      "CollapsedStackCollector",
      "HeatmapCollector",
      "GeckoCollector",
      "JsonlCollector",
      "StringTable"
    ],
    "sample_module": "profiling.sampling.sample",
    "sample_module_importable": true,
    "sample_entry_points": {
      "SampleProfiler": "(pid, sample_interval_usec, all_threads, *, mode=0, native=False, gc=True, opcodes=False, skip_non_matching_threads=True, collect_stats=False, blocking=False)",
      "dump_stack": "(pid, *, all_threads=False, mode=3, async_aware=None, native=False, gc=True, opcodes=False, blocking=False)",
      "sample": "(pid, collector, *, duration_sec=None, all_threads=False, realtime_stats=False, mode=0, async_aware=None, native=False, gc=True, opcodes=False, blocking=False)",
      "sample_live": "(pid, collector, *, duration_sec=None, all_threads=False, realtime_stats=False, mode=0, async_aware=None, native=False, gc=True, opcodes=False, blocking=False)"
    },
    "cli_subcommands": [
      "run",
      "attach",
      "dump",
      "replay"
    ],
    "cli_attach_options": [
      "-h",
      "--help",
      "--live",
      "-r",
      "--sampling-rate",
      "-d",
      "--duration",
      "-a",
      "--all-threads",
      "--realtime-stats",
      "--native",
      "--no-gc",
      "--opcodes",
      "--async-aware",
      "--subprocesses",
      "--blocking",
      "--mode",
      "--async-mode",
      "--pstats",
      "--collapsed",
      "--flamegraph",
      "--gecko",
      "--heatmap",
      "--diff-flamegraph",
      "--jsonl",
      "--binary",
      "--compression",
      "-o",
      "--output",
      "--browser",
      "--sort",
      "-l",
      "--limit",
      "--no-summary"
    ],
    "cli_help_returncode": 0,
    "cli_attach_help_returncode": 0
  },
  "sys_monitoring": {
    "available": true,
    "events": [
      "BRANCH",
      "BRANCH_LEFT",
      "BRANCH_RIGHT",
      "CALL",
      "C_RAISE",
      "C_RETURN",
      "EXCEPTION_HANDLED",
      "INSTRUCTION",
      "JUMP",
      "LINE",
      "NO_EVENTS",
      "PY_RESUME",
      "PY_RETURN",
      "PY_START",
      "PY_THROW",
      "PY_UNWIND",
      "PY_YIELD",
      "RAISE",
      "RERAISE",
      "STOP_ITERATION"
    ]
  },
  "external_pid_attach_supported": "untested"
}
```
