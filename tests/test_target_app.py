import importlib

import pytest
from fastapi.testclient import TestClient

import target_app.main as target_main

client = TestClient(target_main.app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_responds_while_idle_and_after_stress() -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/cpu", params={"iterations": 500}).status_code == 200
    assert client.get("/block", params={"duration_ms": 10}).status_code == 200
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_work() -> None:
    response = client.get("/work")
    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {"result", "elapsed_ms"}
    assert payload["result"] == {"count": 100, "checksum": 328350}
    assert isinstance(payload["elapsed_ms"], (int, float))
    assert 0 <= payload["elapsed_ms"] < 5000.0


def test_cpu_default() -> None:
    response = client.get("/cpu")
    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {"iterations", "checksum", "elapsed_ms"}
    assert payload["iterations"] == 200_000
    assert isinstance(payload["checksum"], int)
    assert isinstance(payload["elapsed_ms"], (int, float))
    assert 0 <= payload["elapsed_ms"] < 10_000.0


def test_cpu_custom_iterations() -> None:
    response = client.get("/cpu", params={"iterations": 1000})
    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {"iterations", "checksum", "elapsed_ms"}
    assert payload["iterations"] == 1000
    assert isinstance(payload["checksum"], int)
    assert isinstance(payload["elapsed_ms"], (int, float))
    assert 0 <= payload["elapsed_ms"] < 5000.0


@pytest.mark.parametrize("bad_iterations", [0, -1, target_main.MAX_CPU_ITERATIONS + 1])
def test_cpu_out_of_range_returns_422(bad_iterations: int) -> None:
    response = client.get("/cpu", params={"iterations": bad_iterations})
    assert response.status_code == 422


def test_cpu_env_override_and_clamp(monkeypatch: pytest.MonkeyPatch) -> None:
    try:
        with monkeypatch.context() as m:
            m.setenv("TARGET_CPU_ITERATIONS", "1500")
            reloaded = importlib.reload(target_main)
            local_client = TestClient(reloaded.app)
            response = local_client.get("/cpu")
            assert response.status_code == 200
            assert response.json()["iterations"] == 1500

        with monkeypatch.context() as m:
            m.setenv("TARGET_CPU_ITERATIONS", str(target_main.MAX_CPU_ITERATIONS + 1000))
            reloaded = importlib.reload(target_main)
            assert reloaded.DEFAULT_CPU_ITERATIONS == target_main.MAX_CPU_ITERATIONS
    finally:
        importlib.reload(target_main)


def test_block_default_50ms() -> None:
    response = client.get("/block")
    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {"blocked_ms", "elapsed_ms"}
    assert payload["blocked_ms"] == 50.0
    assert isinstance(payload["elapsed_ms"], (int, float))
    assert 45.0 <= payload["elapsed_ms"] < 5000.0


def test_block_custom_duration() -> None:
    requested_ms = 20.0
    response = client.get("/block", params={"duration_ms": requested_ms})
    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {"blocked_ms", "elapsed_ms"}
    assert payload["blocked_ms"] == requested_ms
    assert isinstance(payload["elapsed_ms"], (int, float))
    assert (requested_ms - 5.0) <= payload["elapsed_ms"] < 5000.0


@pytest.mark.parametrize("bad_duration", [0.0, 0.5, -10.0, target_main.MAX_BLOCK_MS + 1.0])
def test_block_out_of_range_returns_422(bad_duration: float) -> None:
    response = client.get("/block", params={"duration_ms": bad_duration})
    assert response.status_code == 422


def test_block_env_override_and_clamp(monkeypatch: pytest.MonkeyPatch) -> None:
    try:
        with monkeypatch.context() as m:
            m.setenv("TARGET_BLOCK_MS", "20")
            reloaded = importlib.reload(target_main)
            local_client = TestClient(reloaded.app)
            response = local_client.get("/block")
            assert response.status_code == 200
            payload = response.json()
            assert payload["blocked_ms"] == 20.0
            assert 15.0 <= payload["elapsed_ms"] < 5000.0

        with monkeypatch.context() as m:
            m.setenv("TARGET_BLOCK_MS", str(target_main.MAX_BLOCK_MS + 500.0))
            reloaded = importlib.reload(target_main)
            assert reloaded.DEFAULT_BLOCK_MS == target_main.MAX_BLOCK_MS
    finally:
        importlib.reload(target_main)


def test_chain_default_and_custom_depth() -> None:
    response = client.get("/chain", params={"depth": 5, "duration_ms": 15.0})
    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {"depth", "frames_traversed", "duration_ms", "elapsed_ms"}
    assert payload["depth"] == 5
    assert payload["frames_traversed"] == 5
    assert payload["duration_ms"] == 15.0
    assert 10.0 <= payload["elapsed_ms"] < 5000.0


@pytest.mark.parametrize(
    "params",
    [
        {"depth": 0},
        {"depth": 11},
        {"duration_ms": 0.5},
        {"duration_ms": target_main.MAX_BLOCK_MS + 1.0},
    ],
)
def test_chain_out_of_range_returns_422(params: dict[str, int | float]) -> None:
    response = client.get("/chain", params=params)
    assert response.status_code == 422
