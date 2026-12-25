import asyncio
import os
import time

from fastapi import FastAPI, Query

app = FastAPI(title="TachyonPulse Target Workload")

MAX_CPU_ITERATIONS = 5_000_000
MAX_BLOCK_MS = 1_000.0


def _read_default_int(env_name: str, fallback: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(env_name)
    if raw is None:
        return fallback
    try:
        value = int(raw)
    except ValueError:
        return fallback
    return max(minimum, min(maximum, value))


def _read_default_float(env_name: str, fallback: float, minimum: float, maximum: float) -> float:
    raw = os.getenv(env_name)
    if raw is None:
        return fallback
    try:
        value = float(raw)
    except ValueError:
        return fallback
    return max(minimum, min(maximum, value))


DEFAULT_CPU_ITERATIONS = _read_default_int("TARGET_CPU_ITERATIONS", 200_000, 1, MAX_CPU_ITERATIONS)
DEFAULT_BLOCK_MS = _read_default_float("TARGET_BLOCK_MS", 50.0, 1.0, MAX_BLOCK_MS)


def _cpu_burn(iterations: int) -> int:
    """Run a deterministic CPU-bound loop with bounded memory."""
    acc = 0
    for i in range(iterations):
        acc = (acc + (i * i + 3 * i)) % 1_000_003
    return acc


async def _transform_items(count: int = 100) -> dict[str, int | float]:
    """Simulate non-blocking async I/O followed by a lightweight data transform."""
    await asyncio.sleep(0.05)
    values = [i * i for i in range(count)]
    return {
        "count": len(values),
        "checksum": sum(values),
    }


@app.get("/health")
async def health() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok"}


@app.get("/work")
async def work() -> dict[str, object]:
    """Run non-blocking async work and return the result with elapsed time."""
    start = time.perf_counter()
    result = await _transform_items()
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return {
        "result": result,
        "elapsed_ms": elapsed_ms,
    }


@app.get("/cpu")
async def cpu(
    iterations: int = Query(default=DEFAULT_CPU_ITERATIONS, ge=1, le=MAX_CPU_ITERATIONS),
) -> dict[str, int | float]:
    """Run a controlled CPU-bound loop and return checksum with elapsed time."""
    start = time.perf_counter()
    checksum = _cpu_burn(iterations)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return {
        "iterations": iterations,
        "checksum": checksum,
        "elapsed_ms": elapsed_ms,
    }


@app.get("/block")
async def block(
    duration_ms: float = Query(default=DEFAULT_BLOCK_MS, ge=1.0, le=MAX_BLOCK_MS),
) -> dict[str, float]:
    """Intentionally block the asyncio event loop using time.sleep()."""
    start = time.perf_counter()
    time.sleep(duration_ms / 1000.0)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return {
        "blocked_ms": duration_ms,
        "elapsed_ms": elapsed_ms,
    }


async def _chain_inner(duration_ms: float, remaining_depth: int) -> int:
    """Leaf coroutine in the /chain await stack."""
    if remaining_depth > 0:
        return await _chain_inner(duration_ms, remaining_depth - 1) + 1
    await asyncio.sleep(duration_ms / 1000.0)
    return 1


async def _chain_middle(duration_ms: float, remaining_depth: int) -> int:
    """Middle coroutine in the /chain await stack."""
    return await _chain_inner(duration_ms, remaining_depth) + 1


async def _chain_outer(duration_ms: float, depth: int) -> int:
    """Outer coroutine in the /chain await stack."""
    extra_depth = max(0, depth - 3)
    return await _chain_middle(duration_ms, extra_depth) + 1


@app.get("/chain")
async def chain(
    depth: int = Query(default=3, ge=1, le=10),
    duration_ms: float = Query(default=50.0, ge=1.0, le=MAX_BLOCK_MS),
) -> dict[str, int | float]:
    """Run a nested async await chain (outer -> middle -> inner) for async profiling."""
    start = time.perf_counter()
    frames_traversed = await _chain_outer(duration_ms, depth)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return {
        "depth": depth,
        "frames_traversed": frames_traversed,
        "duration_ms": duration_ms,
        "elapsed_ms": elapsed_ms,
    }
