from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field


class ContainerMetrics(BaseModel):
    """Resource utilization metrics for one container."""

    model_config = ConfigDict(extra="forbid")

    cpu_utilization_percent: float | None = None
    memory_usage_bytes: float | None = None
    memory_limit_bytes: float | None = None

    @computed_field(return_type=float | None)
    @property
    def memory_utilization_ratio(self) -> float | None:
        """Return memory usage as a ratio of the configured limit."""
        if self.memory_usage_bytes is None or self.memory_limit_bytes is None:
            return None
        if self.memory_limit_bytes <= 0:
            return None
        return self.memory_usage_bytes / self.memory_limit_bytes


class ServiceMetrics(BaseModel):
    """HTTP performance metrics for one service."""

    model_config = ConfigDict(extra="forbid")

    request_rate_per_second: float | None = None
    error_rate_percent: float | None = None
    latency_p95_ms: float | None = None


class MetricsSnapshot(BaseModel):
    """A timestamped snapshot of infrastructure and application metrics."""

    model_config = ConfigDict(extra="forbid")

    collected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    containers: dict[str, ContainerMetrics] = Field(default_factory=dict)
    services: dict[str, ServiceMetrics] = Field(default_factory=dict)
