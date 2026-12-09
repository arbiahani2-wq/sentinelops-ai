import asyncio
from typing import Any

import pytest

from sentinelops.collectors.metrics import (
    MetricsCollector,
    MetricsCollectorError,
)


def make_vector(label: str, values: dict[str, float]) -> dict[str, Any]:
    """Build a Prometheus instant-vector response."""
    return {
        "resultType": "vector",
        "result": [
            {
                "metric": {label: name},
                "value": [1700000000, str(value)],
            }
            for name, value in values.items()
        ],
    }


class FakePrometheusClient:
    """Simulate Prometheus responses without network access."""

    def __init__(
        self,
        responses: dict[str, dict[str, Any]] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.responses = responses or {}
        self.error = error
        self.queries: list[str] = []
        self.active_queries = 0
        self.max_concurrent_queries = 0

    async def query(self, expression: str) -> dict[str, Any]:
        self.queries.append(expression)
        self.active_queries += 1
        self.max_concurrent_queries = max(
            self.max_concurrent_queries,
            self.active_queries,
        )

        try:
            await asyncio.sleep(0)

            if self.error is not None:
                raise self.error

            return self.responses[expression]
        finally:
            self.active_queries -= 1


@pytest.mark.asyncio
async def test_collect_builds_complete_metrics_snapshot() -> None:
    responses = {
        MetricsCollector.CPU_QUERY: make_vector(
            "container_name",
            {"cart": 25.0, "email": 0.10},
        ),
        MetricsCollector.MEMORY_QUERY: make_vector(
            "container_name",
            {"cart": 80000000, "email": 70000000},
        ),
        MetricsCollector.MEMORY_LIMIT_QUERY: make_vector(
            "container_name",
            {"cart": 100000000, "email": 100000000},
        ),
        MetricsCollector.REQUEST_RATE_QUERY: make_vector(
            "service_name",
            {"frontend": 2.5, "cart": 1.2},
        ),
        MetricsCollector.ERROR_RATE_QUERY: make_vector(
            "service_name",
            {"frontend": 1.5, "cart": 0.0},
        ),
        MetricsCollector.P95_LATENCY_QUERY: make_vector(
            "service_name",
            {"frontend": 250.0, "cart": 40.0},
        ),
    }

    client = FakePrometheusClient(responses)
    collector = MetricsCollector(client)

    snapshot = await collector.collect()

    assert len(client.queries) == 6
    assert set(snapshot.containers) == {"cart", "email"}
    assert set(snapshot.services) == {"frontend", "cart"}

    assert snapshot.containers["cart"].cpu_utilization_percent == 25.0
    assert snapshot.containers["cart"].memory_usage_bytes == 80000000
    assert snapshot.containers["cart"].memory_limit_bytes == 100000000

    assert snapshot.services["frontend"].request_rate_per_second == 2.5
    assert snapshot.services["frontend"].error_rate_percent == 1.5
    assert snapshot.services["frontend"].latency_p95_ms == 250.0

    assert snapshot.containers["email"].memory_usage_bytes == 70000000
    assert snapshot.services["cart"].error_rate_percent == 0.0
    assert snapshot.collected_at is not None


@pytest.mark.asyncio
async def test_collect_executes_queries_concurrently() -> None:
    responses = {
        MetricsCollector.CPU_QUERY: make_vector("container_name", {}),
        MetricsCollector.MEMORY_QUERY: make_vector("container_name", {}),
        MetricsCollector.MEMORY_LIMIT_QUERY: make_vector("container_name", {}),
        MetricsCollector.REQUEST_RATE_QUERY: make_vector("service_name", {}),
        MetricsCollector.ERROR_RATE_QUERY: make_vector("service_name", {}),
        MetricsCollector.P95_LATENCY_QUERY: make_vector("service_name", {}),
    }

    client = FakePrometheusClient(responses)
    await MetricsCollector(client).collect()

    assert client.max_concurrent_queries == 6


@pytest.mark.asyncio
async def test_collect_wraps_prometheus_errors() -> None:
    client = FakePrometheusClient(error=ConnectionError("Prometheus unavailable"))
    collector = MetricsCollector(client)

    with pytest.raises(
        MetricsCollectorError,
        match="Failed to collect metrics",
    ):
        await collector.collect()


def test_extract_vector_rejects_missing_result() -> None:
    with pytest.raises(MetricsCollectorError, match="'result' must be a list"):
        MetricsCollector._extract_vector({}, "container_name")


def test_extract_vector_rejects_invalid_labels() -> None:
    data = {
        "result": [
            {"metric": [], "value": [1700000000, "0.5"]},
        ],
    }

    with pytest.raises(MetricsCollectorError, match="metric labels"):
        MetricsCollector._extract_vector(data, "container_name")


def test_extract_vector_rejects_missing_label() -> None:
    data = {
        "result": [
            {"metric": {"job": "cart"}, "value": [1700000000, "0.5"]},
        ],
    }

    with pytest.raises(MetricsCollectorError, match="Missing or invalid"):
        MetricsCollector._extract_vector(data, "container_name")


def test_extract_vector_rejects_invalid_sample() -> None:
    data = {
        "result": [
            {"metric": {"container_name": "cart"}, "value": "invalid"},
        ],
    }

    with pytest.raises(MetricsCollectorError, match="sample format"):
        MetricsCollector._extract_vector(data, "container_name")


def test_extract_vector_rejects_non_numeric_value() -> None:
    data = {
        "result": [
            {"metric": {"container_name": "cart"}, "value": [1700000000, "invalid"]},
        ],
    }

    with pytest.raises(MetricsCollectorError, match="Invalid numeric value"):
        MetricsCollector._extract_vector(data, "container_name")


def test_extract_vector_rejects_non_finite_value() -> None:
    data = {
        "result": [
            {"metric": {"container_name": "cart"}, "value": [1700000000, "NaN"]},
        ],
    }

    with pytest.raises(MetricsCollectorError, match="Non-finite"):
        MetricsCollector._extract_vector(data, "container_name")


def test_extract_vector_rejects_invalid_series() -> None:
    data = {
        "result": [
            "invalid-series",
        ],
    }

    with pytest.raises(
        MetricsCollectorError,
        match="Invalid Prometheus series format",
    ):
        MetricsCollector._extract_vector(data, "container_name")
