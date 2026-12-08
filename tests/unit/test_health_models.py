from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from sentinelops.models.health import (
    HealthCheck,
    HealthSnapshot,
    HealthStatus,
)


def test_health_status_values():
    assert HealthStatus.HEALTHY == "healthy"
    assert HealthStatus.DEGRADED == "degraded"
    assert HealthStatus.UNHEALTHY == "unhealthy"
    assert HealthStatus.UNKNOWN == "unknown"


def test_health_check_defaults():
    check = HealthCheck()

    assert check.status == HealthStatus.UNKNOWN
    assert check.message is None
    assert check.details == {}
    assert check.checked_at.tzinfo == UTC


def test_health_check_custom_values():
    check = HealthCheck(
        status=HealthStatus.HEALTHY,
        message="Container is running",
        details={"running": True, "restarts": 0},
    )

    assert check.status == HealthStatus.HEALTHY
    assert check.message == "Container is running"
    assert check.details["running"] is True
    assert check.details["restarts"] == 0


def test_health_check_rejects_invalid_status():
    with pytest.raises(ValidationError):
        HealthCheck(status="invalid")


def test_health_check_rejects_extra_fields():
    with pytest.raises(ValidationError):
        HealthCheck(unexpected_field="value")


def test_health_snapshot_defaults():
    snapshot = HealthSnapshot()

    assert snapshot.overall_status == HealthStatus.UNKNOWN
    assert snapshot.components == {}
    assert snapshot.collected_at.tzinfo == UTC


def test_health_snapshot_with_components():
    snapshot = HealthSnapshot(
        overall_status=HealthStatus.DEGRADED,
        components={
            "prometheus": HealthCheck(
                status=HealthStatus.HEALTHY,
                message="Prometheus available",
            ),
            "cart": HealthCheck(
                status=HealthStatus.UNHEALTHY,
                message="Container unavailable",
            ),
        },
    )

    assert snapshot.overall_status == HealthStatus.DEGRADED
    assert snapshot.components["prometheus"].status == HealthStatus.HEALTHY
    assert snapshot.components["cart"].status == HealthStatus.UNHEALTHY


def test_health_snapshot_rejects_invalid_timestamp():
    with pytest.raises(ValidationError):
        HealthSnapshot(collected_at="not-a-date")


def test_health_check_accepts_explicit_timestamp():
    timestamp = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    check = HealthCheck(checked_at=timestamp)

    assert check.checked_at == timestamp
