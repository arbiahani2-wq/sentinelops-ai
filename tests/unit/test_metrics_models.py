from datetime import UTC

import pytest
from pydantic import ValidationError

from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
    ServiceMetrics,
)


def test_container_metrics_accepts_resource_values() -> None:
    metrics = ContainerMetrics(
        cpu_utilization_percent=25.0,
        memory_usage_bytes=73400320,
        memory_limit_bytes=104857600,
    )

    assert metrics.cpu_utilization_percent == 25.0
    assert metrics.memory_usage_bytes == 73400320
    assert metrics.memory_limit_bytes == 104857600


def test_container_metrics_defaults_missing_values_to_none() -> None:
    metrics = ContainerMetrics()

    assert metrics.cpu_utilization_percent is None
    assert metrics.memory_usage_bytes is None
    assert metrics.memory_limit_bytes is None


def test_container_metrics_rejects_invalid_numeric_value() -> None:
    with pytest.raises(ValidationError):
        ContainerMetrics(cpu_utilization_percent="not-a-number")


def test_service_metrics_accepts_http_values() -> None:
    metrics = ServiceMetrics(
        request_rate_per_second=12.5,
        error_rate_percent=2.0,
        latency_p95_ms=85.0,
    )

    assert metrics.request_rate_per_second == 12.5
    assert metrics.error_rate_percent == 2.0
    assert metrics.latency_p95_ms == 85.0


def test_metrics_snapshot_has_utc_timestamp_and_empty_defaults() -> None:
    snapshot = MetricsSnapshot()

    assert snapshot.collected_at.tzinfo == UTC
    assert snapshot.containers == {}
    assert snapshot.services == {}


def test_metrics_snapshot_validates_nested_models() -> None:
    snapshot = MetricsSnapshot(
        containers={
            "email": {"memory_usage_bytes": 73400320},
        },
        services={
            "frontend": {"latency_p95_ms": 85.0},
        },
    )

    assert isinstance(snapshot.containers["email"], ContainerMetrics)
    assert isinstance(snapshot.services["frontend"], ServiceMetrics)


def test_metrics_models_reject_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ContainerMetrics(unexpected_field=123)
