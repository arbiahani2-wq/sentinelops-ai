from typing import Any

import pytest

from sentinelops.agents import create_anomaly_detector_agent
from sentinelops.models.anomaly import AnomalySeverity


class FakePrometheusClient:
    """Small deterministic Prometheus client for integration tests."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    async def query(self, expression: str) -> dict[str, Any]:
        self.queries.append(expression)

        if "container_cpu_utilization_ratio" in expression:
            return self._vector("container_name", "checkout", 95.0)

        if "container_memory_usage_total_bytes" in expression:
            return self._vector("container_name", "checkout", 96_000_000)

        if "container_memory_usage_limit_bytes" in expression:
            return self._vector("container_name", "checkout", 100_000_000)

        if "http_server_request_duration_seconds_bucket" in expression:
            return self._vector("service_name", "frontend", 3500)

        if (
            "http_server_request_duration_seconds_count" in expression
            and "http_response_status_code" in expression
        ):
            return self._vector("service_name", "frontend", 6)

        if "http_server_request_duration_seconds_count" in expression:
            return self._vector("service_name", "frontend", 10)

        raise AssertionError(f"Unexpected Prometheus query: {expression}")

    @staticmethod
    def _vector(label: str, name: str, value: float) -> dict[str, Any]:
        return {
            "result": [
                {
                    "metric": {label: name},
                    "value": [1000, str(value)],
                }
            ]
        }


@pytest.mark.asyncio
async def test_factory_builds_agent_and_runs_full_detection_pipeline():
    client = FakePrometheusClient()

    agent = create_anomaly_detector_agent(client)
    report = await agent.run()

    assert len(client.queries) == 6
    assert report.agent_name == "anomaly_detector"
    assert report.has_anomalies is True
    assert report.anomaly_count == 4

    assert {anomaly.metric_name for anomaly in report.anomalies} == {
        "cpu_utilization_percent",
        "memory_utilization_ratio",
        "error_rate_percent",
        "latency_p95_ms",
    }

    assert all(anomaly.severity == AnomalySeverity.CRITICAL for anomaly in report.anomalies)

    assert report.metrics_snapshot.containers["checkout"].memory_utilization_ratio == 0.96


@pytest.mark.asyncio
async def test_factory_supports_custom_rules_path(tmp_path):
    rules_file = tmp_path / "rules.toml"
    rules_file.write_text(
        """
        version = 1
        threshold_rules = []
        zscore_rules = []
        ewma_rules = []
        isolation_forest_rules = []
        """
    )

    client = FakePrometheusClient()
    agent = create_anomaly_detector_agent(client, rules_path=rules_file)

    report = await agent.run()

    assert report.anomalies == []
    assert len(client.queries) == 6
