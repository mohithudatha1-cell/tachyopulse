"""Aggregate folded stack profiles and normalized Capture files deterministically.

Runnable as ``python -m profiler.aggregate``. Does not modify ``python -m profiler <pid>``.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Iterable, Sequence

from profiler.schema import (
    SUPPORTED_SCHEMA_VERSIONS,
    Capture,
    Sample,
    SchemaValidationError,
    load_capture,
)

THREAD_TOKEN_RE = re.compile(r"^tid:\d+$")
TASK_TOKEN_RE = re.compile(r"^<task>:Task-\d+:0$")
NORMALIZED_TASK_TOKEN = "<task>:Task:0"


class AggregationError(ValueError):
    """Raised when an input cannot be aggregated (e.g., raw Tachyon JSONL)."""


@dataclass
class AggregateStats:
    """Accounting details returned by aggregation functions."""

    input_total: int = 0
    output_total: int = 0
    dropped_min_count_total: int = 0
    dropped_min_count_stacks: int = 0
    malformed_lines: int = 0
    blank_lines: int = 0
    unique_stacks: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class AggregateResult:
    """Aggregated folded stack counts plus accounting stats."""

    counts: dict[str, int]
    stats: AggregateStats

    def format_folded(self) -> str:
        """Render counts in deterministic lexicographical stack order with LF newlines."""
        return format_folded(self.counts)


def _normalize_stack_string(
    stack_str: str,
    *,
    drop_thread_ids: bool = False,
    normalize_tasks: bool = False,
) -> str | None:
    tokens = [tok.strip() for tok in stack_str.split(";") if tok.strip()]
    if not tokens:
        return None
    if drop_thread_ids and THREAD_TOKEN_RE.match(tokens[0]):
        tokens = tokens[1:]
    if not tokens:
        return None
    if normalize_tasks:
        tokens = [
            NORMALIZED_TASK_TOKEN if TASK_TOKEN_RE.match(tok) else tok
            for tok in tokens
        ]
    return ";".join(tokens)


def sample_to_stack(
    sample: Sample,
    *,
    drop_thread_ids: bool = False,
    normalize_tasks: bool = False,
) -> str:
    """Convert a normalized Sample into its semicolon-delimited folded stack string."""
    tokens: list[str] = []
    if sample.thread_id is not None and not drop_thread_ids:
        tokens.append(f"tid:{sample.thread_id}")
    if sample.task_id is not None:
        if sample.task_id.startswith("<task>:"):
            task_token = sample.task_id
        else:
            task_token = f"<task>:{sample.task_id}:0"
        if normalize_tasks and TASK_TOKEN_RE.match(task_token):
            task_token = NORMALIZED_TASK_TOKEN
        tokens.append(task_token)
    for frame in sample.frames:
        tokens.append(f"{frame.file}:{frame.function}:{frame.line}")
    return ";".join(tokens)


def format_folded(counts: dict[str, int]) -> str:
    """Serialize stack->count mapping deterministically.

    Ordering rule: sort ascending by stack string using Python ``str``
    lexicographical (Unicode code-point) order. Always uses ``\\n`` (LF)
    newlines, UTF-8 encoding at write time, and a single trailing ``\\n``
    for non-empty output (empty dict produces ``""``).
    """
    if not counts:
        return ""
    lines = [f"{stack} {counts[stack]}" for stack in sorted(counts.keys())]
    return "\n".join(lines) + "\n"


def capture_to_folded(
    capture: Capture,
    *,
    drop_thread_ids: bool = False,
    normalize_tasks: bool = False,
) -> str:
    """Convert a normalized Capture object into deterministic folded-stack text.

    Async/task frames are formatted as ``<task>:Task-N:0`` to match the
    dashboard parser (unless ``normalize_tasks=True``, which rewrites them
    to ``<task>:Task:0``).
    """
    counts: dict[str, int] = {}
    for sample in capture.samples:
        stack = sample_to_stack(
            sample,
            drop_thread_ids=drop_thread_ids,
            normalize_tasks=normalize_tasks,
        )
        if not stack:
            continue
        counts[stack] = counts.get(stack, 0) + sample.weight
    return format_folded(counts)


def _ingest_folded_lines(
    lines: Iterable[str],
    source_name: str,
    counts: dict[str, int],
    stats: AggregateStats,
    *,
    drop_thread_ids: bool = False,
    normalize_tasks: bool = False,
) -> None:
    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            stats.blank_lines += 1
            continue

        parts = stripped.rsplit(None, 1)
        if len(parts) != 2:
            stats.malformed_lines += 1
            stats.errors.append(
                f"{source_name}:{line_no}: expected '<stack> <count>'"
            )
            continue

        stack_raw, count_str = parts
        if not count_str.isdigit():
            stats.malformed_lines += 1
            stats.errors.append(
                f"{source_name}:{line_no}: invalid count {count_str!r}"
            )
            continue

        count = int(count_str)
        if count <= 0:
            stats.malformed_lines += 1
            stats.errors.append(
                f"{source_name}:{line_no}: count must be positive, got {count}"
            )
            continue

        normalized = _normalize_stack_string(
            stack_raw,
            drop_thread_ids=drop_thread_ids,
            normalize_tasks=normalize_tasks,
        )
        if normalized is None:
            stats.malformed_lines += 1
            stats.errors.append(
                f"{source_name}:{line_no}: empty stack after normalization"
            )
            continue

        counts[normalized] = counts.get(normalized, 0) + count
        stats.input_total += count


def _ingest_jsonl_path(
    path: Path,
    counts: dict[str, int],
    stats: AggregateStats,
    *,
    drop_thread_ids: bool = False,
    normalize_tasks: bool = False,
) -> None:
    first_non_empty: str | None = None
    with path.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            stripped = raw_line.strip()
            if stripped:
                first_non_empty = stripped
                break

    if first_non_empty is None:
        return

    try:
        first_obj = json.loads(first_non_empty)
    except json.JSONDecodeError as exc:
        raise AggregationError(
            f"Invalid JSON in {path}: line 1 could not be parsed ({exc})"
        ) from exc

    if not isinstance(first_obj, dict):
        raise AggregationError(f"Expected JSON object on line 1 of {path}")

    rec_type = first_obj.get("type")
    if rec_type in {"meta", "string_table", "frame_table", "agg", "end"}:
        raise AggregationError(
            f"Raw Tachyon JSONL input ({path}) contains no full call stacks and cannot be aggregated. "
            "Re-run the sampler with folded output (.folded) or convert to a normalized Capture file."
        )

    if rec_type != "header":
        raise AggregationError(
            f"Unrecognized JSONL file {path}: expected normalized Capture header "
            f"(type='header', schema_version in {sorted(SUPPORTED_SCHEMA_VERSIONS)}), "
            f"got type={rec_type!r}. For raw Tachyon collector output, use a .folded file instead."
        )

    try:
        capture = load_capture(path)
    except SchemaValidationError as exc:
        raise AggregationError(f"Invalid Capture file {path}: {exc}") from exc

    _ingest_capture(
        capture,
        counts,
        stats,
        drop_thread_ids=drop_thread_ids,
        normalize_tasks=normalize_tasks,
    )


def _ingest_capture(
    capture: Capture,
    counts: dict[str, int],
    stats: AggregateStats,
    *,
    drop_thread_ids: bool = False,
    normalize_tasks: bool = False,
) -> None:
    for sample in capture.samples:
        stack = sample_to_stack(
            sample,
            drop_thread_ids=drop_thread_ids,
            normalize_tasks=normalize_tasks,
        )
        if not stack:
            stats.malformed_lines += 1
            continue
        counts[stack] = counts.get(stack, 0) + sample.weight
        stats.input_total += sample.weight


def aggregate(
    inputs: Sequence[str | Path | Capture],
    *,
    drop_thread_ids: bool = False,
    normalize_tasks: bool = False,
    min_count: int = 1,
) -> AggregateResult:
    """Aggregate one or more ``.folded`` files, normalized Capture JSONL files, or ``Capture`` objects.

    Merges identical stacks and sums their counts. Applies ``--min-count`` filtering
    after merging. Preserves the invariant:
    ``output_total + dropped_min_count_total == input_total``.
    """
    if min_count < 1:
        raise ValueError(f"min_count must be >= 1, got {min_count}")

    counts: dict[str, int] = {}
    stats = AggregateStats()

    for item in inputs:
        if isinstance(item, Capture):
            _ingest_capture(
                item,
                counts,
                stats,
                drop_thread_ids=drop_thread_ids,
                normalize_tasks=normalize_tasks,
            )
            continue

        path = Path(item)
        if not path.exists():
            raise FileNotFoundError(f"Input file does not exist: {path}")

        suffix = path.suffix.lower()
        if suffix == ".folded":
            with path.open("r", encoding="utf-8") as fh:
                _ingest_folded_lines(
                    fh,
                    str(path),
                    counts,
                    stats,
                    drop_thread_ids=drop_thread_ids,
                    normalize_tasks=normalize_tasks,
                )
        elif suffix == ".jsonl":
            _ingest_jsonl_path(
                path,
                counts,
                stats,
                drop_thread_ids=drop_thread_ids,
                normalize_tasks=normalize_tasks,
            )
        else:
            raise AggregationError(
                f"Unsupported input format for {path}: expected .folded or normalized Capture .jsonl"
            )

    if min_count > 1:
        filtered: dict[str, int] = {}
        for stack, count in counts.items():
            if count < min_count:
                stats.dropped_min_count_total += count
                stats.dropped_min_count_stacks += 1
            else:
                filtered[stack] = count
        counts = filtered

    stats.output_total = sum(counts.values())
    stats.unique_stacks = len(counts)
    return AggregateResult(counts=counts, stats=stats)


def aggregate_folded_text(
    text: str,
    *,
    source_name: str = "<string>",
    drop_thread_ids: bool = False,
    normalize_tasks: bool = False,
    min_count: int = 1,
) -> AggregateResult:
    """Aggregate raw folded-stack text directly (convenience helper for tests/callers)."""
    if min_count < 1:
        raise ValueError(f"min_count must be >= 1, got {min_count}")

    counts: dict[str, int] = {}
    stats = AggregateStats()
    _ingest_folded_lines(
        text.splitlines(),
        source_name,
        counts,
        stats,
        drop_thread_ids=drop_thread_ids,
        normalize_tasks=normalize_tasks,
    )

    if min_count > 1:
        filtered: dict[str, int] = {}
        for stack, count in counts.items():
            if count < min_count:
                stats.dropped_min_count_total += count
                stats.dropped_min_count_stacks += 1
            else:
                filtered[stack] = count
        counts = filtered

    stats.output_total = sum(counts.values())
    stats.unique_stacks = len(counts)
    return AggregateResult(counts=counts, stats=stats)


def write_folded(path: str | Path, text: str) -> Path:
    """Write folded-stack text as UTF-8 with LF-only newlines."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Normalize just in case a caller passed CRLF text.
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    with target.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(normalized)
    return target


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m profiler.aggregate",
        description="Aggregate .folded and/or normalized Capture (.jsonl) files into a deterministic folded stack profile.",
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="One or more .folded or normalized Capture .jsonl files.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output .folded path (defaults to stdout, UTF-8 LF).",
    )
    parser.add_argument(
        "--drop-thread-ids",
        action="store_true",
        help="Remove leading tid:N frames and merge identical stacks across threads.",
    )
    parser.add_argument(
        "--normalize-tasks",
        action="store_true",
        help="Replace <task>:Task-N:0 frames with <task>:Task:0 and merge.",
    )
    parser.add_argument(
        "--min-count",
        type=int,
        default=1,
        help="Drop merged stacks with total count strictly less than N (default: 1).",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=0,
        help="Print the top N stacks by count to stderr.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any malformed lines are encountered.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.min_count < 1:
        print(f"error: --min-count must be >= 1, got {args.min_count}", file=sys.stderr)
        return 2
    if args.top < 0:
        print(f"error: --top must be >= 0, got {args.top}", file=sys.stderr)
        return 2

    try:
        result = aggregate(
            args.inputs,
            drop_thread_ids=args.drop_thread_ids,
            normalize_tasks=args.normalize_tasks,
            min_count=args.min_count,
        )
    except (AggregationError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    output_text = result.format_folded()
    if args.output is not None:
        write_folded(args.output, output_text)
    else:
        sys.stdout.buffer.write(output_text.encode("utf-8"))
        sys.stdout.buffer.flush()

    stats = result.stats
    if stats.dropped_min_count_total > 0:
        print(
            f"dropped {stats.dropped_min_count_total} samples across "
            f"{stats.dropped_min_count_stacks} stacks below --min-count {args.min_count}",
            file=sys.stderr,
        )

    if stats.malformed_lines > 0:
        print(
            f"skipped {stats.malformed_lines} malformed line(s)",
            file=sys.stderr,
        )

    if args.top > 0:
        top_items = sorted(
            result.counts.items(),
            key=lambda kv: (-kv[1], kv[0]),
        )[: args.top]
        print(
            f"top {len(top_items)} stacks (output total={stats.output_total}):",
            file=sys.stderr,
        )
        for stack, count in top_items:
            print(f"  {count:6d}  {stack}", file=sys.stderr)

    if args.strict and stats.malformed_lines > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
