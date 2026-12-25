# TachyonPulse — Setup (Day 2 scaffold)

This file describes the project layout and the first setup steps. It will be expanded as each module is built.

## Requirements

- Python 3.15 (target runtime from the brief). Check with `py -3.15 --version`. If it is not installed, the project cannot be installed as configured; see `docs/compatibility-audit.md`.
- Git for Windows.
- Node.js (only needed from Day 13, for the dashboard).

## Create a virtual environment (PowerShell)

Run from the repository root:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

If activation is blocked by execution policy, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again.

## Verify the install

```powershell
python -c "import profiler, compiler, api, target_app; print('scaffold ok')"
python -m pytest
```

At Day 2 there are no tests yet, so pytest reporting "no tests collected" is expected.

## Folder layout

- `profiler/` — external sampler, async walker, blocker detector (Modules A and B).
- `compiler/` — folded-stack output and snapshot diff (Module C).
- `api/` — FastAPI control service and WebSocket stream (Module D).
- `target_app/` — separate FastAPI workload used for testing. It must not contain profiler hooks.
- `dashboard/` — React and D3 UI (Module D), added on Day 13.
- `tests/` — unit tests per module.
- `benchmarks/` — overhead benchmark scripts and results.
- `reports/mid-review/` — evidence for the 27–30 December review.
- `docs/` — requirements, architecture, compatibility, and setup notes.

## CLI usage

Run the profiler CLI with the `.venv` active (sampling is not implemented yet on Day 7; the CLI validates the target PID and options):

```powershell
python -m profiler --help
python -m profiler <PID> --duration 5 --rate 100 --async-aware
```

Accepted options (validated only, not acted on yet):
- `--duration` (`0.1`–`3600.0` seconds, default `10.0`)
- `--rate` (`1`–`10000` Hz, default `100`)
- `--async-aware` (flag)
- `--output` (optional file path; must not be empty or an existing directory)

Verified error cases (all return non-zero exit codes with no traceback):
- Non-integer PID (`python -m profiler abc`): exit `2`, `invalid PID 'abc': must be a positive integer`
- Zero PID (`python -m profiler 0`): exit `2`, `invalid PID 0: must be a positive integer greater than 0`
- Negative PID (`python -m profiler -5`): exit `2`, `invalid PID -5: must be a positive integer greater than 0`
- Nonexistent PID (`python -m profiler 99999999`): exit `1`, `process with PID 99999999 does not exist or has already exited`
- Own PID (`python -c "import os, sys; from profiler.cli import main; sys.exit(main([str(os.getpid())]))"`): exit `1`, `cannot profile the profiler CLI's own process`

## Status

Scaffold only. No profiler functionality is implemented or verified yet.
