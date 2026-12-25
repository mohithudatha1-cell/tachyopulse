# TachyonPulse — Compatibility Audit (Day 1, 11 Dec 2026)

This audit records what was checked, what was verified, and what is still open. Nothing here is marked as working unless it was actually run.

## Verified so far

| Item | Result | Evidence |
|---|---|---|
| Project folder | Empty; not a git repository as seen from the working sandbox | `ls -la` on the mounted `TachyonPulse` folder returned no files |
| Sandbox OS | Ubuntu 22.04.5 LTS, x86_64 | `/etc/os-release`, `uname -m` |
| Sandbox Python | 3.10.12 only | `python3 --version`; `python3.13`/`3.14`/`3.15` not found |

The sandbox is not the target machine. External PID attachment must be tested on the development machine, which is Windows 11 Home (10.0.26300).

## Not yet verified (must be checked on the Windows machine)

| Item | Why it matters | How to check (PowerShell) |
|---|---|---|
| Python 3.15 build present | Required by the brief | `py -0p` then `py -3.15 --version` |
| Tachyon profiler API present and its invocation | Core of Module A | Inspect `py -3.15 -c "import sys; print(sys.version)"` and the stdlib for the Tachyon module |
| External PID attachment on Windows | Brief does not specify OS; attach may require elevation | Start a dummy Python process, then attempt attach with the verified API |
| `sys.monitoring` event coverage | Needed for blocker detection (Module B) | `py -3.15 -c "import sys; print(sys.monitoring)"` and list available events |
| Frame-pointer / async-aware stack features | Needed for `--async-aware` | Confirm against the Python 3.15 docs/build |
| Rust toolchain need | Only if the compiler path requires it | Decide after the sample format is defined (Day 9) |
| Git remote and branch state | Two commits exist per the brief, not visible here | `git log --oneline -5`, `git remote -v`, `git branch` |

## Windows machine check results (run on the development machine)

| Check | Command | Result |
|---|---|---|
| Installed Python launchers | `py -0p` | Python 3.13 (`C:\Program Files\Python313\python.exe`, default) and Python 3.11 (`C:\Users\SUMIT\AppData\Local\Programs\Python\Python311\python.exe`) |
| Python 3.15 (first attempt) | `py -3.15 --version` | Not found: "No suitable Python runtime found" |
| Python 3.15 install | `py install 3.15` | Installed Python 3.15.3 at `C:\Users\SUMIT\AppData\Local\Python\pythoncore-3.15-64\python.exe` |
| Python 3.15 runs | `py -3.15 --version` | `Python 3.15.3` (tags/v3.15.3, MSC v.1952, 64-bit AMD64) |
| `sys.monitoring` present | `py -3.15 -c "import sys; print(hasattr(sys, 'monitoring'))"` | `True` |
| Tachyon module in stdlib | Search `Lib` for `*tachyon*` | Only `Lib\profiling\sampling\_assets\tachyon-logo.png` found. No Tachyon Python module found by name. |

Conclusion so far: Python 3.15.3 is installed and `sys.monitoring` is available. The Tachyon profiler API is not yet confirmed. The search found a logo asset under `profiling\sampling`, which suggests a sampling package exists there, but a logo is not evidence of the API. Source-level evidence (checked in the 3.15.3 install): `profiling.sampling` imports cleanly and has a CLI with `run`, `attach <pid>`, `dump <pid>`, and `replay` commands (`py -3.15 -m profiling.sampling --help`). `sample.py` attaches through `_remote_debugging.RemoteUnwinder(pid)` and `_is_process_running` uses `os.kill(pid, 0)`. There is also a Windows-specific path that resolves a venv launcher to its child Python PID. Live attach verified (Windows 11, Python 3.15.3, run as the normal user, no elevation): `py -3.15 -m profiling.sampling attach <pid>` attached to a separate dummy Python process running a 120-second sleep script. It captured about 117,000 samples over 117.46 seconds at roughly 1,000 samples/sec, with 0.00% error rate and 1 missed sample (0.00%). The profile attributed nearly all samples to the target's `<module>` line, which is expected for a sleep script. Not yet verified: attach against an async FastAPI workload, whether the 3.15 sampler reports asyncio task trees (the `--async-aware` requirement), and whether elevation is needed for processes owned by other users. External PID attach on Windows is also still untested. If the sampling module cannot attach to another process, this must go to the mentor before building Module A on it.

## Open risks

1. If Python 3.15 or the Tachyon API is not available on Windows, the plan says to stop and ask the mentor, not to substitute another profiler (`py-spy`, `cProfile`, `yappi`). Record the evidence and raise it.
2. If external attach is not possible on Windows, a supported Linux/WSL target environment may be needed. This is a question for the mentor.
3. The under-2% overhead target is unmeasured and must not be claimed without benchmark data.

## Status

Blocked on Python 3.15. The Windows check `py -3.15 --version` failed, so Days 3 onward (which need the target runtime for profiler work) cannot be verified until a Python 3.15 build is installed or the mentor approves a different target environment. Day 3's target app itself does not depend on Tachyon and could proceed on Python 3.11 or 3.13 if the mentor agrees, but that is a plan change and needs approval first.
