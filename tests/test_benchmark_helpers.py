"""Unit tests for benchmark helper functions using SYNTHETIC inputs.

Does NOT run the full live benchmark inside pytest.
"""

from __future__ import annotations

import json

import pytest

from scripts.benchmark_overhead import (
    aggregate_runs,
    is_within_noise,
    parse_target_pid,
    pct_delta,
    percentile,
    render_markdown_report,
    summarize_latencies,
)


def test_percentile_synthetic_values() -> None:
    # SYNTHETIC input: evenly spaced 1..10
    values = [float(x) for x in range(1, 11)]
    assert percentile(values, 0.0) == 1.0
    assert percentile(values, 50.0) == pytest.approx(5.5)
    assert percentile(values, 95.0) == pytest.approx(9.55)
    assert percentile(values, 100.0) == 10.0


def test_summarize_latencies_synthetic() -> None:
    # SYNTHETIC input
    res = summarize_latencies([1.0, 2.0, 3.0, 4.0], wall_sec=2.0)
    assert res["count"] == 4.0
    assert res["mean_ms"] == pytest.approx(2.5)
    assert res["rps"] == pytest.approx(2.0)
    assert res["p95_ms"] <= 4.0
    assert res["p99_ms"] <= 4.0


def test_aggregate_runs_and_noise_synthetic() -> None:
    # SYNTHETIC inputs
    base_runs = [
        {"mean_ms": 1.0, "p95_ms": 2.0, "p99_ms": 3.0, "rps": 100.0},
        {"mean_ms": 1.2, "p95_ms": 2.2, "p99_ms": 3.2, "rps": 95.0},
        {"mean_ms": 1.4, "p95_ms": 2.4, "p99_ms": 3.4, "rps": 90.0},
    ]
    other_runs = [
        {"mean_ms": 1.3, "p95_ms": 2.5, "p99_ms": 3.5, "rps": 92.0},
        {"mean_ms": 1.5, "p95_ms": 2.7, "p99_ms": 3.7, "rps": 88.0},
        {"mean_ms": 1.6, "p95_ms": 2.8, "p99_ms": 3.8, "rps": 85.0},
    ]
    base_agg = aggregate_runs(base_runs)
    other_agg = aggregate_runs(other_runs)

    assert base_agg["mean_ms"] == {"median": 1.2, "min": 1.0, "max": 1.4}
    assert pct_delta(other_agg["mean_ms"]["median"], base_agg["mean_ms"]["median"]) == pytest.approx(25.0)
    assert is_within_noise(other_agg["mean_ms"], base_agg["mean_ms"]) is True
    assert is_within_noise({"min": 5.0, "max": 6.0}, base_agg["mean_ms"]) is False


def test_parse_target_pid() -> None:
    assert parse_target_pid("Starting target_app (PID: 12345)") == 12345
    assert parse_target_pid("INFO:     Uvicorn running on http://127.0.0.1:8000") is None


def test_render_markdown_report_json_shape_synthetic() -> None:
    # SYNTHETIC payload matching the benchmark JSON schema
    def _agg(m: float, r: float) -> dict[str, dict[str, float]]:
        return {
            "mean_ms": {"median": m, "min": m - 0.1, "max": m + 0.1},
            "p95_ms": {"median": m + 1.0, "min": m + 0.8, "max": m + 1.2},
            "p99_ms": {"median": m + 2.0, "min": m + 1.8, "max": m + 2.2},
            "rps": {"median": r, "min": r - 5.0, "max": r + 5.0},
        }

    payload = {
        "schema_version": 1,
        "environment": {
            "timestamp_utc": "2026-12-24T00:00:00+00:00",
            "os": "Synthetic OS",
            "os_version": "0.0",
            "cpu_model": "Synthetic CPU",
            "physical_cores": 4,
            "logical_cores": 8,
            "ram_gb": 16.0,
            "python_build": "3.15.3 (synthetic)",
            "packages": {"fastapi": "0.0.0", "httpx": "0.0.0"},
            "heavy_apps_note": "none",
        },
        "workload": {
            "warmup_requests": 100,
            "health_seq_requests": 1000,
            "work_seq_requests": 100,
            "cpu_seq_requests": 100,
            "concurrent_clients": 10,
            "concurrent_requests_per_client": 100,
            "runs_per_mode": 5,
        },
        "modes": [
            {
                "id": "baseline",
                "label": "Baseline (no profiler)",
                "summary": {
                    k: _agg(1.0, 500.0)
                    for k in ("health_seq", "work_seq", "cpu_seq", "health_conc10")
                },
            },
            {
                "id": "sampler_100hz",
                "label": "Sampler 100 Hz",
                "summary": {
                    k: _agg(1.05, 490.0)
                    for k in ("health_seq", "work_seq", "cpu_seq", "health_conc10")
                },
            },
        ],
    }

    # Ensure JSON serializability of the expected shape
    roundtrip = json.loads(json.dumps(payload))
    md = render_markdown_report(roundtrip)
    assert "# Mid-Review Overhead Benchmark" in md
    assert "Baseline (no profiler)" in md
    assert "Sampler 100 Hz" in md
    assert "yes (ranges overlap)" in md
