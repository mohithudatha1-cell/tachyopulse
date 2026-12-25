"""Local overhead benchmark for TachyonPulse against target_app.

Uses only the Python standard library and ``httpx``. Starts ``target_app``
fresh for each profiling mode, attaches using the real Python PID printed by
``target_app`` (not the venv launcher wrapper PID), runs 5 repetitions per mode,
and writes raw JSON plus a Markdown summary report.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_JSON_OUT = REPO_ROOT / "benchmarks" / "results" / "mid-review-overhead.json"
DEFAULT_MD_OUT = REPO_ROOT / "reports" / "mid-review" / "overhead.md"

WARMUP_REQUESTS = 100
HEALTH_SEQ_REQUESTS = 1000
WORK_SEQ_REQUESTS = 100
CPU_SEQ_REQUESTS = 100
CONC_CLIENTS = 10
CONC_REQUESTS_PER_CLIENT = 100
DEFAULT_RUNS = 5

PID_RE = re.compile(r"Starting target_app \(PID:\s*(\d+)\)")

MODES: list[dict[str, Any]] = [
    {"id": "baseline", "label": "Baseline (no profiler)", "kind": "none"},
    {"id": "sampler_100hz", "label": "Sampler 100 Hz", "kind": "sampler", "rate_hz": 100, "async_aware": False},
    {"id": "sampler_1000hz", "label": "Sampler 1000 Hz", "kind": "sampler", "rate_hz": 1000, "async_aware": False},
    {"id": "sampler_100hz_async", "label": "Sampler 100 Hz (--async-aware)", "kind": "sampler", "rate_hz": 100, "async_aware": True},
    {"id": "blocker_20ms", "label": "Blocker detector (20 ms)", "kind": "blocker", "threshold_ms": 20.0},
]

WORKLOAD_LABELS = {
    "health_seq": "/health (1000 seq)",
    "work_seq": "/work (100 seq)",
    "cpu_seq": "/cpu (100 seq)",
    "health_conc10": "/health (10 concurrent x 100)",
}


def percentile(values: list[float], pct: float) -> float:
    """Compute a linear-interpolated percentile (0..100) from non-empty floats."""
    if not values:
        raise ValueError("percentile() requires a non-empty list of values")
    if not (0.0 <= pct <= 100.0):
        raise ValueError(f"percentile must be in [0, 100], got {pct}")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return ordered[lo]
    weight = rank - lo
    return ordered[lo] * (1.0 - weight) + ordered[hi] * weight


def summarize_latencies(latencies_ms: list[float], wall_sec: float) -> dict[str, float]:
    """Summarize a single workload run's latency list (ms) and wall duration (s)."""
    if not latencies_ms:
        raise ValueError("latencies_ms must be non-empty")
    if wall_sec <= 0:
        raise ValueError(f"wall_sec must be > 0, got {wall_sec}")
    return {
        "count": float(len(latencies_ms)),
        "wall_sec": round(wall_sec, 4),
        "mean_ms": round(statistics.fmean(latencies_ms), 4),
        "p95_ms": round(percentile(latencies_ms, 95.0), 4),
        "p99_ms": round(percentile(latencies_ms, 99.0), 4),
        "rps": round(len(latencies_ms) / wall_sec, 2),
    }


def aggregate_runs(runs: list[dict[str, float]]) -> dict[str, dict[str, float]]:
    """Aggregate repeated run metrics into median, min, and max."""
    if not runs:
        raise ValueError("runs must be non-empty")
    metrics = ("mean_ms", "p95_ms", "p99_ms", "rps")
    out: dict[str, dict[str, float]] = {}
    for metric in metrics:
        vals = [float(r[metric]) for r in runs]
        out[metric] = {
            "median": round(statistics.median(vals), 4),
            "min": round(min(vals), 4),
            "max": round(max(vals), 4),
        }
    return out


def pct_delta(value: float, baseline: float) -> float:
    """Percentage change of ``value`` relative to ``baseline``."""
    if baseline == 0:
        return 0.0
    return round(((value - baseline) / baseline) * 100.0, 2)


def is_within_noise(
    mode_stats: dict[str, float],
    baseline_stats: dict[str, float],
) -> bool:
    """Return True if [min, max] ranges of mode and baseline overlap."""
    return not (mode_stats["min"] > baseline_stats["max"] or mode_stats["max"] < baseline_stats["min"])


def parse_target_pid(line: str) -> int | None:
    """Extract the real Python child PID from target_app's startup line."""
    match = PID_RE.search(line)
    return int(match.group(1)) if match else None


def _run_ps_json(command: str) -> Any:
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def collect_environment_info() -> dict[str, Any]:
    """Collect host hardware, OS, Python, package, and background-load metadata."""
    info: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "os": platform.platform(),
        "os_version": platform.version(),
        "machine": platform.machine(),
        "python_version": platform.python_version(),
        "python_build": sys.version,
        "cpu_model": platform.processor() or "unknown",
        "logical_cores": os.cpu_count(),
        "physical_cores": None,
        "ram_gb": None,
        "packages": {},
        "top_processes_by_cpu": [],
        "heavy_apps_note": "",
    }

    for pkg in ("fastapi", "uvicorn", "httpx", "pytest"):
        try:
            info["packages"][pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            info["packages"][pkg] = None

    if sys.platform == "win32":
        cpu_data = _run_ps_json(
            "Get-CimInstance Win32_Processor | Select-Object -First 1 Name,NumberOfCores,NumberOfLogicalProcessors | ConvertTo-Json"
        )
        if isinstance(cpu_data, dict):
            if cpu_data.get("Name"):
                info["cpu_model"] = str(cpu_data["Name"]).strip()
            if cpu_data.get("NumberOfCores"):
                info["physical_cores"] = int(cpu_data["NumberOfCores"])
            if cpu_data.get("NumberOfLogicalProcessors"):
                info["logical_cores"] = int(cpu_data["NumberOfLogicalProcessors"])

        ram_data = _run_ps_json(
            "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory | ConvertTo-Json"
        )
        if isinstance(ram_data, (int, float)):
            info["ram_gb"] = round(float(ram_data) / (1024 ** 3), 2)

        os_data = _run_ps_json(
            "Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber | ConvertTo-Json"
        )
        if isinstance(os_data, dict):
            info["os"] = f"{os_data.get('Caption', '').strip()} (Build {os_data.get('BuildNumber', '')})"
            info["os_version"] = str(os_data.get("Version", info["os_version"]))

        top_procs = _run_ps_json(
            "Get-Process | Sort-Object CPU -Descending | Select-Object -First 8 Name,@{N='CPU_s';E={[math]::Round($_.CPU,1)}},@{N='WS_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}} | ConvertTo-Json"
        )
        if isinstance(top_procs, dict):
            top_procs = [top_procs]
        if isinstance(top_procs, list):
            info["top_processes_by_cpu"] = top_procs
            heavy = [p.get("Name", "") for p in top_procs if (p.get("WS_MB") or 0) >= 500]
            info["heavy_apps_note"] = (
                f"Processes >= 500 MB WS observed: {', '.join(heavy)}"
                if heavy
                else "No processes >= 500 MB WS observed at snapshot time."
            )

    return info


def start_target_app(base_url: str = DEFAULT_BASE_URL) -> tuple[subprocess.Popen[str], int]:
    """Start target_app in a subprocess and return (Popen, real_python_pid)."""
    proc = subprocess.Popen(
        [sys.executable, "-m", "target_app.run"],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    assert proc.stdout is not None
    real_pid: int | None = None
    lines: list[str] = []

    def _reader() -> None:
        nonlocal real_pid
        for line in proc.stdout:  # type: ignore[union-attr]
            lines.append(line)
            if real_pid is None:
                parsed = parse_target_pid(line)
                if parsed is not None:
                    real_pid = parsed

    reader_thread = threading.Thread(target=_reader, daemon=True)
    reader_thread.start()

    deadline = time.monotonic() + 20.0
    healthy = False
    with httpx.Client(timeout=2.0) as client:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(
                    f"target_app exited early with code {proc.returncode}: {''.join(lines)}"
                )
            try:
                resp = client.get(f"{base_url}/health")
                if resp.status_code == 200 and real_pid is not None:
                    healthy = True
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)

    if not healthy or real_pid is None:
        stop_target_app(proc, real_pid)
        raise RuntimeError(f"target_app did not become healthy in time: {''.join(lines)}")
    return proc, real_pid


def stop_target_app(proc: subprocess.Popen[str], real_pid: int | None = None) -> None:
    """Terminate target_app and its child Python PID if on Windows venv."""
    if sys.platform == "win32" and real_pid is not None and real_pid != proc.pid:
        subprocess.run(
            ["taskkill", "/PID", str(real_pid), "/F"],
            capture_output=True,
            check=False,
        )
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )


def _run_sequential(client: httpx.Client, url: str, count: int) -> dict[str, float]:
    latencies: list[float] = []
    t_wall_start = time.perf_counter()
    for _ in range(count):
        t0 = time.perf_counter()
        resp = client.get(url)
        resp.raise_for_status()
        latencies.append((time.perf_counter() - t0) * 1000.0)
    wall_sec = time.perf_counter() - t_wall_start
    return summarize_latencies(latencies, wall_sec)


def _run_concurrent_health(
    base_url: str,
    clients: int = CONC_CLIENTS,
    requests_per_client: int = CONC_REQUESTS_PER_CLIENT,
) -> dict[str, float]:
    barrier = threading.Barrier(clients)

    def _worker() -> list[float]:
        local_lats: list[float] = []
        with httpx.Client(timeout=10.0) as client:
            barrier.wait()
            for _ in range(requests_per_client):
                t0 = time.perf_counter()
                resp = client.get(f"{base_url}/health")
                resp.raise_for_status()
                local_lats.append((time.perf_counter() - t0) * 1000.0)
        return local_lats

    t_wall_start = time.perf_counter()
    all_latencies: list[float] = []
    with ThreadPoolExecutor(max_workers=clients) as pool:
        for res in pool.map(lambda _: _worker(), range(clients)):
            all_latencies.extend(res)
    wall_sec = time.perf_counter() - t_wall_start
    return summarize_latencies(all_latencies, wall_sec)


def _attach_blocker_detector(pid: int, threshold_ms: float, out_path: Path) -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "profiler",
            str(pid),
            "--detect-blockers",
            "--block-threshold-ms",
            str(threshold_ms),
            "--blocker-output",
            str(out_path),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"failed to inject blocker detector into PID {pid}: {proc.stderr or proc.stdout}"
        )


def _start_sampler(
    pid: int,
    *,
    rate_hz: int,
    async_aware: bool,
    duration_sec: float,
    out_path: Path,
) -> subprocess.Popen[str]:
    cmd = [
        sys.executable,
        "-m",
        "profiler",
        str(pid),
        "--rate",
        str(rate_hz),
        "--duration",
        str(duration_sec),
        "--output",
        str(out_path),
    ]
    if async_aware:
        cmd.append("--async-aware")
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    # Brief pause so Tachyon attaches before the workload starts.
    time.sleep(0.5)
    if proc.poll() is not None:
        out, err = proc.communicate()
        raise RuntimeError(f"sampler exited early ({proc.returncode}): {err or out}")
    return proc


def run_single_workload(
    base_url: str,
    *,
    health_seq: int = HEALTH_SEQ_REQUESTS,
    work_seq: int = WORK_SEQ_REQUESTS,
    cpu_seq: int = CPU_SEQ_REQUESTS,
    conc_clients: int = CONC_CLIENTS,
    conc_per_client: int = CONC_REQUESTS_PER_CLIENT,
    warmup: int = WARMUP_REQUESTS,
) -> dict[str, dict[str, float]]:
    """Run one complete workload pass against a live target_app."""
    with httpx.Client(timeout=15.0) as client:
        for _ in range(warmup):
            resp = client.get(f"{base_url}/health")
            resp.raise_for_status()
        health_res = _run_sequential(client, f"{base_url}/health", health_seq)
        work_res = _run_sequential(client, f"{base_url}/work", work_seq)
        cpu_res = _run_sequential(client, f"{base_url}/cpu", cpu_seq)
    conc_res = _run_concurrent_health(base_url, conc_clients, conc_per_client)
    return {
        "health_seq": health_res,
        "work_seq": work_res,
        "cpu_seq": cpu_res,
        "health_conc10": conc_res,
    }


def run_mode(
    mode: dict[str, Any],
    *,
    runs: int = DEFAULT_RUNS,
    base_url: str = DEFAULT_BASE_URL,
    sampler_duration_sec: float = 20.0,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Start target_app fresh for one mode and execute ``runs`` repetitions."""
    mode_id = mode["id"]
    log(f"\n=== Mode: {mode['label']} ({runs} runs) ===")
    proc, real_pid = start_target_app(base_url)
    log(f"Started target_app (launcher PID={proc.pid}, real Python PID={real_pid})")
    run_records: list[dict[str, dict[str, float]]] = []
    sampler_notes: list[str] = []

    try:
        with tempfile.TemporaryDirectory(prefix=f"tp_bench_{mode_id}_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            if mode["kind"] == "blocker":
                blocker_file = tmp_path / "blockers.jsonl"
                _attach_blocker_detector(real_pid, float(mode["threshold_ms"]), blocker_file)
                log(f"Injected blocker detector at {mode['threshold_ms']} ms into PID {real_pid}")
                time.sleep(0.3)

            for run_idx in range(1, runs + 1):
                sampler_proc: subprocess.Popen[str] | None = None
                if mode["kind"] == "sampler":
                    out_file = tmp_path / f"{mode_id}_run{run_idx}.folded"
                    sampler_proc = _start_sampler(
                        real_pid,
                        rate_hz=int(mode["rate_hz"]),
                        async_aware=bool(mode["async_aware"]),
                        duration_sec=sampler_duration_sec,
                        out_path=out_file,
                    )

                t0 = time.perf_counter()
                result = run_single_workload(base_url)
                elapsed = time.perf_counter() - t0
                run_records.append(result)

                if sampler_proc is not None:
                    still_running = sampler_proc.poll() is None
                    stdout, stderr = sampler_proc.communicate(timeout=max(30.0, sampler_duration_sec + 10.0))
                    if sampler_proc.returncode != 0:
                        raise RuntimeError(
                            f"sampler failed in {mode_id} run {run_idx}: {stderr or stdout}"
                        )
                    note = (
                        f"run {run_idx}: workload={elapsed:.2f}s, "
                        f"sampler_covered_full_run={still_running}, "
                        f"bytes={out_file.stat().st_size if out_file.exists() else 0}"
                    )
                    sampler_notes.append(note)
                    log(
                        f"  run {run_idx}/{runs} ({elapsed:.2f}s) | "
                        f"health mean={result['health_seq']['mean_ms']:.3f}ms "
                        f"work mean={result['work_seq']['mean_ms']:.3f}ms "
                        f"cpu mean={result['cpu_seq']['mean_ms']:.3f}ms "
                        f"conc10 rps={result['health_conc10']['rps']:.1f} "
                        f"[sampler active={still_running}]"
                    )
                else:
                    log(
                        f"  run {run_idx}/{runs} ({elapsed:.2f}s) | "
                        f"health mean={result['health_seq']['mean_ms']:.3f}ms "
                        f"work mean={result['work_seq']['mean_ms']:.3f}ms "
                        f"cpu mean={result['cpu_seq']['mean_ms']:.3f}ms "
                        f"conc10 rps={result['health_conc10']['rps']:.1f}"
                    )
    finally:
        stop_target_app(proc, real_pid)

    summary: dict[str, dict[str, dict[str, float]]] = {}
    for workload_key in WORKLOAD_LABELS:
        summary[workload_key] = aggregate_runs([r[workload_key] for r in run_records])

    return {
        "id": mode_id,
        "label": mode["label"],
        "config": {k: v for k, v in mode.items() if k not in ("id", "label")},
        "target_launcher_pid": proc.pid,
        "target_real_pid": real_pid,
        "runs": run_records,
        "summary": summary,
        "sampler_notes": sampler_notes,
    }


def render_markdown_report(payload: dict[str, Any]) -> str:
    """Render a readable Markdown report from the saved benchmark JSON payload."""
    env = payload["environment"]
    wl = payload["workload"]
    modes = payload["modes"]
    baseline = next(m for m in modes if m["id"] == "baseline")

    lines: list[str] = [
        "# Mid-Review Overhead Benchmark",
        "",
        f"Generated: `{env['timestamp_utc']}`",
        "",
        "## Test Setup",
        "",
        f"- **OS**: {env['os']} (`{env['os_version']}`)",
        f"- **CPU**: {env['cpu_model']} ({env['physical_cores']} physical / {env['logical_cores']} logical cores)",
        f"- **RAM**: {env['ram_gb']} GB",
        f"- **Python**: `{env['python_build'].splitlines()[0]}`",
        f"- **Packages**: "
        + ", ".join(f"`{k}=={v}`" for k, v in env["packages"].items() if v),
        f"- **Background load**: {env['heavy_apps_note']}",
        "- **Workload per run**: "
        f"warm-up {wl['warmup_requests']} reqs to `/health`; "
        f"{wl['health_seq_requests']} sequential `/health`; "
        f"{wl['work_seq_requests']} sequential `/work`; "
        f"{wl['cpu_seq_requests']} sequential `/cpu` (default iterations); "
        f"{wl['concurrent_clients']} concurrent clients x {wl['concurrent_requests_per_client']} `/health` "
        f"(HTTP keep-alive via `httpx`).",
        f"- **Repetitions**: {wl['runs_per_mode']} runs per mode; `target_app` restarted fresh for each mode using its printed real Python PID.",
        "",
    ]

    for wk, wk_label in WORKLOAD_LABELS.items():
        lines.extend(
            [
                f"## {wk_label}",
                "",
                "| Mode | Mean ms (med [min–max]) | Δ vs baseline | p95 ms (med [min–max]) | p99 ms (med [min–max]) | RPS (med [min–max]) | Δ RPS | Within noise? |",
                "| --- | --- | ---: | --- | --- | --- | ---: | --- |",
            ]
        )
        base_s = baseline["summary"][wk]
        for mode in modes:
            s = mode["summary"][wk]
            mean_d = pct_delta(s["mean_ms"]["median"], base_s["mean_ms"]["median"])
            rps_d = pct_delta(s["rps"]["median"], base_s["rps"]["median"])
            noise = "—" if mode["id"] == "baseline" else (
                "yes (ranges overlap)" if is_within_noise(s["mean_ms"], base_s["mean_ms"]) else "no (separated)"
            )
            lines.append(
                f"| {mode['label']} "
                f"| {s['mean_ms']['median']:.3f} [{s['mean_ms']['min']:.3f}–{s['mean_ms']['max']:.3f}] "
                f"| {'—' if mode['id'] == 'baseline' else f'{mean_d:+.2f}%'} "
                f"| {s['p95_ms']['median']:.3f} [{s['p95_ms']['min']:.3f}–{s['p95_ms']['max']:.3f}] "
                f"| {s['p99_ms']['median']:.3f} [{s['p99_ms']['min']:.3f}–{s['p99_ms']['max']:.3f}] "
                f"| {s['rps']['median']:.1f} [{s['rps']['min']:.1f}–{s['rps']['max']:.1f}] "
                f"| {'—' if mode['id'] == 'baseline' else f'{rps_d:+.2f}%'} "
                f"| {noise} |"
            )
        lines.append("")

    lines.extend(
        [
            "## Interpretation & Caveats",
            "",
            "- **Noise check**: `Within noise?` compares whether the `[min, max]` mean-latency range across the 5 runs overlaps with the baseline `[min, max]` range. Overlapping ranges mean the measured delta cannot be cleanly separated from run-to-run variance on this machine.",
            "- **Small sample caveat**: 5 runs per mode on a single developer workstation with background OS processes. Results reflect local loopback (`127.0.0.1:8000`) behavior and should not be generalized directly to production Linux hosts.",
            "- **Raw data**: `benchmarks/results/mid-review-overhead.json`.",
            "- **Command**: `.\\.venv\\Scripts\\python.exe scripts\\benchmark_overhead.py`",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run TachyonPulse mid-review overhead benchmark.")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="Repetitions per mode (default: 5).")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD_OUT)
    parser.add_argument("--sampler-duration", type=float, default=20.0)
    args = parser.parse_args(argv)

    env_info = collect_environment_info()
    print(f"Environment: {env_info['os']} | {env_info['cpu_model']} | {env_info['ram_gb']} GB RAM")
    print(f"Python: {env_info['python_build'].splitlines()[0]}")
    print(f"Load note: {env_info['heavy_apps_note']}")

    mode_results: list[dict[str, Any]] = []
    for mode in MODES:
        mode_results.append(
            run_mode(
                mode,
                runs=args.runs,
                sampler_duration_sec=args.sampler_duration,
            )
        )

    payload: dict[str, Any] = {
        "schema_version": 1,
        "environment": env_info,
        "workload": {
            "warmup_requests": WARMUP_REQUESTS,
            "health_seq_requests": HEALTH_SEQ_REQUESTS,
            "work_seq_requests": WORK_SEQ_REQUESTS,
            "cpu_seq_requests": CPU_SEQ_REQUESTS,
            "concurrent_clients": CONC_CLIENTS,
            "concurrent_requests_per_client": CONC_REQUESTS_PER_CLIENT,
            "runs_per_mode": args.runs,
        },
        "modes": mode_results,
    }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = render_markdown_report(payload)
    args.md_out.parent.mkdir(parents=True, exist_ok=True)
    args.md_out.write_text(md, encoding="utf-8")

    print(f"\nSaved raw JSON -> {args.json_out} ({args.json_out.stat().st_size} bytes)")
    print(f"Saved report   -> {args.md_out} ({args.md_out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
