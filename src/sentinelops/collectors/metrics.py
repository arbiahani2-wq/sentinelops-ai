import asyncio
import math
from typing import Any, Protocol

from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
    ServiceMetrics,
)


class PrometheusQueryClient(Protocol):
    """Interface expected from a Prometheus query client."""

    async def query(self, expression: str) -> dict[str, Any]:
        """Execute an instant PromQL query."""


class MetricsCollectorError(Exception):
    """Raised when metrics cannot be collected or parsed."""


class MetricsCollector:
    """Collect and normalize infrastructure and HTTP metrics."""

    CPU_QUERY = """
        max by (container_name) (
            container_cpu_utilization_ratio
        )
    """

    MEMORY_QUERY = """
        max by (container_name) (
            container_memory_usage_total_bytes
        )
    """

    MEMORY_LIMIT_QUERY = """
        max by (container_name) (
            container_memory_usage_limit_bytes
        )
    """

    REQUEST_RATE_QUERY = """
        sum by (service_name) (
            rate(http_server_request_duration_seconds_count[5m])
        )
    """

    ERROR_RATE_QUERY = """
        (
            sum by (service_name) (
                rate(http_server_request_duration_seconds_count{
                    http_response_status_code=~"5.."
                }[5m])
            )
            or on (service_name)
            (
                0 * sum by (service_name) (
                    rate(http_server_request_duration_seconds_count[5m])
                )
            )
        )
        /
        clamp_min(
            sum by (service_name) (
                rate(http_server_request_duration_seconds_count[5m])
            ),
            1e-9
        )
        * 100
    """

    # The current demo histogram has no finite bucket above 10 seconds.
    # P95 values reaching 10000 ms must therefore be treated as a lower bound.
    P95_LATENCY_QUERY = """
        histogram_quantile(
            0.95,
            sum by (service_name, le) (
                rate(http_server_request_duration_seconds_bucket[15m])
            )
        ) * 1000
    """

    def __init__(self, client: PrometheusQueryClient) -> None:
        self._client = client

    async def collect(self) -> MetricsSnapshot:
        """Fetch all metric groups concurrently and build a snapshot."""

        queries = [
            self.CPU_QUERY,
            self.MEMORY_QUERY,
            self.MEMORY_LIMIT_QUERY,
            self.REQUEST_RATE_QUERY,
            self.ERROR_RATE_QUERY,
            self.P95_LATENCY_QUERY,
        ]

        try:
            responses = await asyncio.gather(*(self._client.query(query) for query in queries))
        except Exception as exc:
            raise MetricsCollectorError("Failed to collect metrics from Prometheus.") from exc

        cpu, memory, memory_limit, request_rate, error_rate, latency_p95 = (
            self._extract_vector(response, label)
            for response, label in zip(
                responses,
                [
                    "container_name",
                    "container_name",
                    "container_name",
                    "service_name",
                    "service_name",
                    "service_name",
                ],
                strict=True,
            )
        )

        container_names = set(cpu) | set(memory) | set(memory_limit)
        service_names = set(request_rate) | set(error_rate) | set(latency_p95)

        containers = {
            name: ContainerMetrics(
                cpu_utilization_percent=cpu.get(name),
                memory_usage_bytes=memory.get(name),
                memory_limit_bytes=memory_limit.get(name),
            )
            for name in sorted(container_names)
        }

        services = {
            name: ServiceMetrics(
                request_rate_per_second=request_rate.get(name),
                error_rate_percent=error_rate.get(name),
                latency_p95_ms=latency_p95.get(name),
            )
            for name in sorted(service_names)
        }

        return MetricsSnapshot(
            containers=containers,
            services=services,
        )

    @staticmethod
    def _extract_vector(
        data: dict[str, Any],
        label_name: str,
    ) -> dict[str, float]:
        """Convert a Prometheus instant vector into a key/value mapping."""

        result = data.get("result")

        if not isinstance(result, list):
            raise MetricsCollectorError(
                "Invalid Prometheus vector response: 'result' must be a list."
            )

        values: dict[str, float] = {}

        for series in result:
            if not isinstance(series, dict):
                raise MetricsCollectorError("Invalid Prometheus series format.")

            labels = series.get("metric")
            sample = series.get("value")

            if not isinstance(labels, dict):
                raise MetricsCollectorError("Invalid Prometheus metric labels.")

            if not isinstance(sample, list) or len(sample) != 2:
                raise MetricsCollectorError("Invalid Prometheus sample format.")

            key = labels.get(label_name)

            if not isinstance(key, str) or not key:
                raise MetricsCollectorError(f"Missing or invalid '{label_name}' label.")

            try:
                value = float(sample[1])
            except (TypeError, ValueError) as exc:
                raise MetricsCollectorError(f"Invalid numeric value for '{key}'.") from exc

            if not math.isfinite(value):
                raise MetricsCollectorError(f"Non-finite metric value received for '{key}'.")

            values[key] = value

        return values
