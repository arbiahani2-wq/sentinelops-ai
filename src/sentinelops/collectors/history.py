import asyncio
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sentinelops.models.anomaly import ResourceType

HistoryKey = tuple[ResourceType, str, str]


@dataclass(frozen=True)
class MetricSeriesQuality:
    sample_count: int
    invalid_sample_count: int
    expected_sample_count: int
    first_sample_at: datetime | None
    last_sample_at: datetime | None
    age_seconds: float | None
    coverage_ratio: float


class CollectedMetricHistory(dict[HistoryKey, list[float]]):
    """Historical values with additional per-series quality metadata."""

    def __init__(
        self,
        values: Mapping[HistoryKey, list[float]] | None = None,
        quality: Mapping[HistoryKey, MetricSeriesQuality] | None = None,
    ) -> None:
        super().__init__(values or {})
        self.quality = dict(quality or {})


class PrometheusRangeQueryClient(Protocol):
    async def query_range(
        self,
        expression: str,
        start: str | int | float,
        end: str | int | float,
        step: str,
    ) -> dict[str, Any]:
        """Execute a Prometheus range query."""


class PrometheusHistoryCollectorError(RuntimeError):
    """Raised when Prometheus history cannot be retrieved or parsed."""


class PrometheusHistoryCollector:
    """Fetch short rolling CPU and memory histories from Prometheus."""

    CPU_QUERY = """
        max by (container_name) (
            container_cpu_utilization_ratio
        )
    """

    MEMORY_RATIO_QUERY = """
        max by (container_name) (
            container_memory_usage_total_bytes
        )
        /
        on (container_name)
        max by (container_name) (
            container_memory_usage_limit_bytes
        )
    """

    def __init__(
        self,
        client: PrometheusRangeQueryClient,
        window_seconds: int = 3600,
        step_seconds: int = 60,
    ) -> None:
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive.")
        if step_seconds <= 0 or step_seconds > window_seconds:
            raise ValueError("step_seconds must be positive and <= window_seconds.")

        self._client = client
        self._window_seconds = window_seconds
        self._step_seconds = step_seconds

    async def collect(self) -> CollectedMetricHistory:
        """Retrieve metric histories and per-series quality information."""

        end = datetime.now(UTC).timestamp()
        start = end - self._window_seconds
        step = f"{self._step_seconds}s"
        expected_samples = self._window_seconds // self._step_seconds + 1

        try:
            cpu_data, memory_data = await asyncio.gather(
                self._client.query_range(self.CPU_QUERY, start, end, step),
                self._client.query_range(self.MEMORY_RATIO_QUERY, start, end, step),
            )

            history: dict[HistoryKey, list[float]] = {}
            quality: dict[HistoryKey, MetricSeriesQuality] = {}

            self._extract_series(
                cpu_data,
                history,
                quality,
                "cpu_utilization_percent",
                end,
                expected_samples,
            )
            self._extract_series(
                memory_data,
                history,
                quality,
                "memory_utilization_ratio",
                end,
                expected_samples,
            )

            return CollectedMetricHistory(history, quality)

        except Exception as exc:
            raise PrometheusHistoryCollectorError(
                "Could not collect CPU and memory history from Prometheus."
            ) from exc

    @staticmethod
    def _extract_series(
        data: dict[str, Any],
        history: dict[HistoryKey, list[float]],
        quality: dict[HistoryKey, MetricSeriesQuality],
        metric_name: str,
        query_end_timestamp: float,
        expected_samples: int,
    ) -> None:
        result = data.get("result")

        if not isinstance(result, list):
            raise ValueError("Invalid Prometheus range response: result must be a list.")

        for series in result:
            if not isinstance(series, dict):
                raise ValueError("Invalid Prometheus range series.")

            labels = series.get("metric")
            samples = series.get("values")

            if not isinstance(labels, dict):
                raise ValueError("Invalid Prometheus metric labels.")

            container_name = labels.get("container_name")
            if not isinstance(container_name, str) or not container_name:
                raise ValueError("Missing container_name label in history.")

            if not isinstance(samples, list):
                raise ValueError("Invalid Prometheus range samples.")

            timestamped_values: list[tuple[float, float]] = []
            invalid_sample_count = 0

            for sample in samples:
                if not isinstance(sample, list) or len(sample) != 2:
                    raise ValueError("Invalid Prometheus range sample.")

                try:
                    timestamp = float(sample[0])
                    value = float(sample[1])
                except (TypeError, ValueError, OverflowError):
                    invalid_sample_count += 1
                    continue

                if not math.isfinite(timestamp) or not math.isfinite(value):
                    invalid_sample_count += 1
                    continue

                try:
                    datetime.fromtimestamp(timestamp, UTC)
                except (OSError, OverflowError, ValueError):
                    invalid_sample_count += 1
                    continue

                timestamped_values.append((timestamp, value))

            timestamped_values.sort(key=lambda item: item[0])

            key = (
                ResourceType.CONTAINER,
                container_name,
                metric_name,
            )

            sample_count = len(timestamped_values)

            if sample_count:
                values = [value for _, value in timestamped_values]
                first_timestamp = timestamped_values[0][0]
                last_timestamp = timestamped_values[-1][0]

                history[key] = values

                quality[key] = MetricSeriesQuality(
                    sample_count=sample_count,
                    invalid_sample_count=invalid_sample_count,
                    expected_sample_count=expected_samples,
                    first_sample_at=datetime.fromtimestamp(first_timestamp, UTC),
                    last_sample_at=datetime.fromtimestamp(last_timestamp, UTC),
                    age_seconds=max(0.0, query_end_timestamp - last_timestamp),
                    coverage_ratio=min(sample_count / expected_samples, 1.0),
                )
            else:
                quality[key] = MetricSeriesQuality(
                    sample_count=0,
                    invalid_sample_count=invalid_sample_count,
                    expected_sample_count=expected_samples,
                    first_sample_at=None,
                    last_sample_at=None,
                    age_seconds=None,
                    coverage_ratio=0.0,
                )
