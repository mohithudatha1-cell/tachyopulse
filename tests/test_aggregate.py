"""Tests for deterministic folded-stack aggregation (Day 15)."""

from __future__ import annotations

from pathlib import Path
import random
import subprocess
import sys

import pytest

from profiler.aggregate import (
    AggregationError,
    aggregate,
    aggregate_folded_text,
    capture_to_folded,
    format_folded,
    write_folded,
)
from profiler.convert import convert_raw
from profiler.schema import Capture, Frame, Sample

REPO_ROOT = Path(__file__).resolve().parent.parent
DAY8_FOLDED = REPO_ROOT / "benchmarks" / "results" / "day8-raw.folded"
DAY11_ASYNC_FOLDED = REPO_ROOT / "benchmarks" / "results" / "day11-async.folded"
DAY9_RAW_JSONL = REPO_ROOT / "benchmarks" / "results" / "day9-raw.jsonl"


def _read_total_from_folded(path: Path) -> int:
    total = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        _, count = stripped.rsplit(None, 1)
        total += int(count)
    return total


@pytest.mark.skipif(not DAY8_FOLDED.exists(), reason="real file benchmarks/results/day8-raw.folded is absent")
def test_day8_totals_preserved_and_lf_only(tmp_path: Path) -> None:
    expected_total = _read_total_from_folded(DAY8_FOLDED)
    result = aggregate([DAY8_FOLDED])

    assert result.stats.input_total == expected_total
    assert result.stats.output_total == expected_total
    assert result.stats.malformed_lines == 0
    assert sum(result.counts.values()) == expected_total

    out_path = tmp_path / "out.folded"
    write_folded(out_path, result.format_folded())
    raw_bytes = out_path.read_bytes()
    assert b"\r" not in raw_bytes
    assert raw_bytes.endswith(b"\n")


@pytest.mark.skipif(not DAY8_FOLDED.exists(), reason="real file benchmarks/results/day8-raw.folded is absent")
def test_shuffled_and_split_inputs_byte_identical() -> None:
    lines = [
        line.strip()
        for line in DAY8_FOLDED.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    baseline = aggregate([DAY8_FOLDED]).format_folded().encode("utf-8")

    shuffled = list(lines)
    random.Random(42).shuffle(shuffled)
    shuffled_out = aggregate_folded_text("\n".join(shuffled)).format_folded().encode("utf-8")
    assert shuffled_out == baseline

    mid = len(lines) // 2
    part_a = "\n".join(lines[:mid])
    part_b = "\n".join(lines[mid:])
    res_a = aggregate_folded_text(part_a)
    res_b = aggregate_folded_text(part_b)
    merged: dict[str, int] = dict(res_a.counts)
    for k, v in res_b.counts.items():
        merged[k] = merged.get(k, 0) + v
    assert format_folded(merged).encode("utf-8") == baseline


@pytest.mark.skipif(
    not (DAY8_FOLDED.exists() and DAY11_ASYNC_FOLDED.exists()),
    reason="real files day8-raw.folded and/or day11-async.folded are absent",
)
def test_merge_two_real_files_sums_correctly() -> None:
    t8 = _read_total_from_folded(DAY8_FOLDED)
    t11 = _read_total_from_folded(DAY11_ASYNC_FOLDED)

    res8 = aggregate([DAY8_FOLDED])
    res11 = aggregate([DAY11_ASYNC_FOLDED])
    merged = aggregate([DAY8_FOLDED, DAY11_ASYNC_FOLDED])

    assert merged.stats.input_total == t8 + t11
    assert merged.stats.output_total == t8 + t11
    assert merged.stats.malformed_lines == 0
    assert merged.stats.unique_stacks == len(set(res8.counts) | set(res11.counts))

    # Ordering rule: ascending Python str lexicographical order.
    keys = list(merged.format_folded().splitlines())
    stacks = [line.rsplit(None, 1)[0] for line in keys]
    assert stacks == sorted(stacks)


@pytest.mark.skipif(not DAY8_FOLDED.exists(), reason="real file benchmarks/results/day8-raw.folded is absent")
def test_round_trip_aggregate_to_convert_raw_matches_counts(tmp_path: Path) -> None:
    res = aggregate([DAY8_FOLDED])
    out_path = tmp_path / "agg.folded"
    write_folded(out_path, res.format_folded())

    capture = convert_raw(out_path)
    assert sum(s.weight for s in capture.samples) == res.stats.output_total

    folded_again = capture_to_folded(capture)
    assert folded_again == res.format_folded()


@pytest.mark.skipif(not DAY11_ASYNC_FOLDED.exists(), reason="real file benchmarks/results/day11-async.folded is absent")
def test_normalize_tasks_option_on_real_async_data() -> None:
    raw_res = aggregate([DAY11_ASYNC_FOLDED])
    norm_res = aggregate([DAY11_ASYNC_FOLDED], normalize_tasks=True)

    assert norm_res.stats.output_total == raw_res.stats.output_total
    assert norm_res.stats.unique_stacks < raw_res.stats.unique_stacks
    assert any("<task>:Task:0" in s for s in norm_res.counts)
    assert not any("<task>:Task-1:0" in s for s in norm_res.counts)


@pytest.mark.skipif(not DAY11_ASYNC_FOLDED.exists(), reason="real file benchmarks/results/day11-async.folded is absent")
def test_drop_thread_ids_on_real_data() -> None:
    raw_res = aggregate([DAY11_ASYNC_FOLDED])
    dropped = aggregate([DAY11_ASYNC_FOLDED], drop_thread_ids=True)

    assert dropped.stats.output_total == raw_res.stats.output_total
    assert not any(s.startswith("tid:") for s in dropped.counts)


@pytest.mark.skipif(not DAY8_FOLDED.exists(), reason="real file benchmarks/results/day8-raw.folded is absent")
def test_min_count_option_reports_dropped_total() -> None:
    raw_res = aggregate([DAY8_FOLDED])
    filtered = aggregate([DAY8_FOLDED], min_count=10)

    assert filtered.stats.output_total + filtered.stats.dropped_min_count_total == raw_res.stats.input_total
    assert filtered.stats.dropped_min_count_total > 0
    assert all(c >= 10 for c in filtered.counts.values())


@pytest.mark.skipif(not DAY9_RAW_JSONL.exists(), reason="real file benchmarks/results/day9-raw.jsonl is absent")
def test_raw_tachyon_jsonl_rejected_with_clear_message() -> None:
    with pytest.raises(AggregationError, match=r"\.folded"):
        aggregate([DAY9_RAW_JSONL])


def test_drop_thread_ids_merges_threads_synthetic() -> None:
    # SYNTHETIC edge case: identical stacks on two different threads.
    text = (
        "tid:101;app.py:main:1;app.py:work:5 4\n"
        "tid:202;app.py:main:1;app.py:work:5 6\n"
    )
    res = aggregate_folded_text(text, drop_thread_ids=True)
    assert res.counts == {"app.py:main:1;app.py:work:5": 10}
    assert res.stats.output_total == 10


def test_empty_input_synthetic(tmp_path: Path) -> None:
    # SYNTHETIC edge case: empty file and empty text.
    empty_file = tmp_path / "empty.folded"
    empty_file.write_text("", encoding="utf-8")

    res = aggregate([empty_file])
    assert res.counts == {}
    assert res.stats.input_total == 0
    assert res.stats.output_total == 0
    assert res.format_folded() == ""


def test_malformed_lines_counted_and_strict_cli(tmp_path: Path) -> None:
    # SYNTHETIC edge case: mix of malformed and valid lines.
    bad = tmp_path / "bad.folded"
    bad.write_text(
        "only_one_token\n"
        "a.py:f:1 notanint\n"
        "a.py:f:1 0\n"
        "tid:1;a.py:f:1 5\n",
        encoding="utf-8",
    )

    res = aggregate([bad])
    assert res.stats.malformed_lines == 3
    assert res.stats.output_total == 5

    # Default CLI exits 0 and reports skipped count to stderr.
    proc_ok = subprocess.run(
        [sys.executable, "-m", "profiler.aggregate", str(bad), "--top", "1"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ok.returncode == 0
    assert "skipped 3 malformed line(s)" in proc_ok.stderr
    assert "top 1 stacks" in proc_ok.stderr

    # --strict exits non-zero when malformed lines exist.
    proc_strict = subprocess.run(
        [sys.executable, "-m", "profiler.aggregate", str(bad), "--strict"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_strict.returncode == 1
    assert "skipped 3 malformed line(s)" in proc_strict.stderr


def test_capture_to_folded_async_task_format_synthetic() -> None:
    # SYNTHETIC edge case: Capture object with thread_id and task_id.
    cap = Capture(
        schema_version="1.1",
        async_aware=True,
        samples=(
            Sample(
                frames=(Frame(file="app.py", function="handler", line=12),),
                weight=3,
                thread_id=42,
                task_id="Task-7",
                is_async=True,
            ),
            Sample(
                frames=(Frame(file="app.py", function="handler", line=12),),
                weight=2,
                thread_id=42,
                task_id="Task-7",
                is_async=True,
            ),
        ),
    )
    out = capture_to_folded(cap)
    assert out == "tid:42;<task>:Task-7:0;app.py:handler:12 5\n"
    assert "\r" not in out


def test_cli_outputs_lf_only_and_handles_empty_synthetic(tmp_path: Path) -> None:
    # SYNTHETIC edge case: CRLF input must yield LF-only output file.
    src = tmp_path / "crlf.folded"
    src.write_bytes(b"z.py:f:1 2\r\na.py:f:1 3\r\n")
    dst = tmp_path / "out.folded"

    proc = subprocess.run(
        [sys.executable, "-m", "profiler.aggregate", str(src), "-o", str(dst)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    raw = dst.read_bytes()
    assert raw == b"a.py:f:1 3\nz.py:f:1 2\n"
