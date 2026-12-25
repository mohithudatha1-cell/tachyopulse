"""Generate real event-loop blocker detection evidence against target_app.

Starts target_app fresh for each threshold:
- Threshold 20 ms: hit /block (50 ms) 20 times, then /health 50 times and /work 50 times.
- Threshold 100 ms: hit /block (50 ms) 20 times, then /health 50 times and /work 50 times.

Saves the real JSONL files to benchmarks/results/ and a summary report to
reports/mid-review/blocker-evidence.md.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import statistics
import subprocess
import sys
import time
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from profiler.blocker import BlockerEvent, read_blocker_events
from scripts.benchmark_overhead import (
    DEFAULT_BASE_URL,
    start_target_app,
    stop_target_app,
)

DEFAULT_OUT_DIR = REPO_ROOT / "benchmarks" / "results"
DEFAULT_MD_OUT = REPO_ROOT / "reports" / "mid-review" / "blocker-evidence.md"

BLOCK_REQUESTS = 20
BLOCK_MS = 50.0
HEALTH_CONTROL_REQUESTS = 50
WORK_CONTROL_REQUESTS = 50


def _inject_detector(pid: int, threshold_ms: float, output_path: Path) -> str:
    cmd = [
        sys.executable,
        "-m",
        "profiler",
        str(pid),
        "--detect-blockers",
        "--block-threshold-ms",
        str(threshold_ms),
        "--blocker-output",
        str(output_path),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"failed to inject detector (threshold={threshold_ms}ms) into PID {pid}: "
            f"{proc.stderr or proc.stdout}"
        )
    print(proc.stdout.strip())
    return " ".join(cmd)


def _classify_events(events: list[BlockerEvent]) -> dict[str, list[BlockerEvent]]:
    groups: dict[str, list[BlockerEvent]] = {"block": [], "health": [], "work": [], "other": []}
    for ev in events:
        cb = ev.callback.lower()
        if "block" in cb:
            groups["block"].append(ev)
        elif "health" in cb:
            groups["health"].append(ev)
        elif "work" in cb or "transform_items" in cb:
            groups["work"].append(ev)
        else:
            groups["other"].append(ev)
    return groups


def _run_threshold_case(threshold_ms: float, output_path: Path) -> dict[str, Any]:
    if output_path.exists():
        output_path.unlink()

    print(f"\n=== Threshold: {threshold_ms} ms -> {output_path.name} ===")
    proc, real_pid = start_target_app(DEFAULT_BASE_URL)
    print(f"Started target_app (launcher PID={proc.pid}, real Python PID={real_pid})")
    inject_cmd = ""
    try:
        inject_cmd = _inject_detector(real_pid, threshold_ms, output_path)
        time.sleep(0.3)

        with httpx.Client(timeout=10.0) as client:
            for _ in range(BLOCK_REQUESTS):
                r = client.get(f"{DEFAULT_BASE_URL}/block", params={"duration_ms": BLOCK_MS})
                r.raise_for_status()
            for _ in range(HEALTH_CONTROL_REQUESTS):
                r = client.get(f"{DEFAULT_BASE_URL}/health")
                r.raise_for_status()
            for _ in range(WORK_CONTROL_REQUESTS):
                r = client.get(f"{DEFAULT_BASE_URL}/work")
                r.raise_for_status()

        # Wait > 2x flush interval (0.5s) so background thread flushes all events.
        time.sleep(1.5)
    finally:
        stop_target_app(proc, real_pid)

    events = read_blocker_events(output_path) if output_path.exists() else []
    groups = _classify_events(events)
    block_durs = [e.duration_ms for e in groups["block"]]
    stats = (
        {
            "min_ms": round(min(block_durs), 3),
            "mean_ms": round(statistics.fmean(block_durs), 3),
            "max_ms": round(max(block_durs), 3),
        }
        if block_durs
        else None
    )

    print(
        f"Events total={len(events)} | /block={len(groups['block'])} "
        f"| /health={len(groups['health'])} | /work={len(groups['work'])} "
        f"| other={len(groups['other'])}"
    )
    if stats:
        print(
            f"/block duration ms: min={stats['min_ms']}, "
            f"mean={stats['mean_ms']}, max={stats['max_ms']}"
        )

    return {
        "threshold_ms": threshold_ms,
        "output_path": str(output_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "target_launcher_pid": proc.pid,
        "target_real_pid": real_pid,
        "inject_command": inject_cmd,
        "total_events": len(events),
        "block_events": len(groups["block"]),
        "health_false_positives": len(groups["health"]),
        "work_false_positives": len(groups["work"]),
        "other_events": len(groups["other"]),
        "block_durations": stats,
        "file_bytes": output_path.stat().st_size if output_path.exists() else 0,
    }


def render_report(cases: list[dict[str, Any]], generated_utc: str) -> str:
    lines = [
        "# Mid-Review Event-Loop Blocker Detection Evidence",
        "",
        f"Generated: `{generated_utc}`",
        "",
        "Each threshold test starts `target_app` fresh, attaches via the printed real Python PID, ",
        f"hits `/block?duration_ms={BLOCK_MS}` {BLOCK_REQUESTS} times, then hits `/health` "
        f"{HEALTH_CONTROL_REQUESTS} times and `/work` {WORK_CONTROL_REQUESTS} times as negative controls.",
        "",
        "## Summary Table",
        "",
        "| Threshold (ms) | Expected `/block` | Found `/block` | `/block` duration min / mean / max (ms) | `/health` FP | `/work` FP | Other | Event file |",
        "| ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |",
    ]
    for c in cases:
        expected = BLOCK_REQUESTS if c["threshold_ms"] < BLOCK_MS else 0
        durs = (
            f"{c['block_durations']['min_ms']} / {c['block_durations']['mean_ms']} / {c['block_durations']['max_ms']}"
            if c["block_durations"]
            else "—"
        )
        lines.append(
            f"| {c['threshold_ms']} | {expected} | {c['block_events']} | {durs} "
            f"| {c['health_false_positives']} | {c['work_false_positives']} | {c['other_events']} "
            f"| `{c['output_path']}` ({c['file_bytes']} bytes) |"
        )

    lines.extend(["", "## Exact Commands Used", ""])
    lines.append("```powershell")
    lines.append(r".\.venv\Scripts\python.exe scripts\blocker_evidence.py")
    lines.append("```")
    lines.append("")
    lines.append("Underlying per-threshold injection commands executed by the script:")
    lines.append("")
    for c in cases:
        lines.append(f"- **{c['threshold_ms']} ms** (target real PID `{c['target_real_pid']}`): `{c['inject_command']}`")
    lines.extend(
        [
            "",
            "## Notes",
            "",
            "- On Windows inside a venv, `target_app` prints the real Python child PID; passing the venv launcher wrapper PID causes `sys.remote_exec` to fail with `Failed to find the PyRuntime section`.",
            "- A 1.5s wait after the final HTTP request ensures the 0.5s background flush thread persists all buffered events before `target_app` is terminated.",
            "- At threshold 100 ms, `/block` requests of 50 ms are below threshold so 0 events are expected.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture real blocker detection evidence.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD_OUT)
    args = parser.parse_args(argv)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    generated_utc = datetime.now(timezone.utc).isoformat()

    cases = [
        _run_threshold_case(20.0, args.out_dir / "mid-review-blockers-20ms.jsonl"),
        _run_threshold_case(100.0, args.out_dir / "mid-review-blockers-100ms.jsonl"),
    ]

    md = render_report(cases, generated_utc)
    args.md_out.parent.mkdir(parents=True, exist_ok=True)
    args.md_out.write_text(md, encoding="utf-8")
    print(f"\nSaved report -> {args.md_out} ({args.md_out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
