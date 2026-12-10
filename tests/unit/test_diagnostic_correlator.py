from datetime import UTC, datetime

from sentinelops.diagnostics.correlator import AnomalyCorrelator
from sentinelops.models.agent import AnomalyDetectionReport
from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.diagnosis import DiagnosticEvidenceSource
from sentinelops.models.health import (
    HealthCheck,
    HealthSnapshot,
    HealthStatus,
)
from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
    ServiceMetrics,
)


def make_anomaly(
    resource_name: str,
    metric_name: str,
    resource_type: ResourceType = ResourceType.CONTAINER,
    observed_value: float = 80.0,
) -> Anomaly:
    return Anomaly(
        resource_type=resource_type,
        resource_name=resource_name,
        metric_name=metric_name,
        observed_value=observed_value,
        detection_method=DetectionMethod.THRESHOLD,
        severity=AnomalySeverity.MEDIUM,
        message=f"{metric_name} is abnormal",
    )


def make_report(
    anomalies: list[Anomaly],
    metrics: MetricsSnapshot | None = None,
) -> AnomalyDetectionReport:
    now = datetime.now(UTC)

    return AnomalyDetectionReport(
        started_at=now,
        completed_at=now,
        duration_ms=1.0,
        metrics_snapshot=metrics or MetricsSnapshot(),
        anomalies=anomalies,
    )


def test_correlates_anomalies_by_resource():
    anomalies = [
        make_anomaly("astronomy-db", "cpu_utilization_percent"),
        make_anomaly("astronomy-db", "memory_utilization_ratio"),
        make_anomaly(
            "flagd-ui",
            "memory_utilization_ratio",
        ),
    ]

    incidents = AnomalyCorrelator().correlate(make_report(anomalies))

    assert len(incidents) == 2

    astronomy = next(
        item for item in incidents
        if item.resource_name == "astronomy-db"
    )

    assert len(astronomy.anomalies) == 2


def test_correlator_returns_stable_resource_order():
    anomalies = [
        make_anomaly("z-container", "cpu"),
        make_anomaly("a-container", "memory"),
    ]

    incidents = AnomalyCorrelator().correlate(make_report(anomalies))

    assert [item.resource_name for item in incidents] == [
        "a-container",
        "z-container",
    ]


def test_attaches_matching_container_metrics():
    snapshot = MetricsSnapshot(
        containers={
            "astronomy-db": ContainerMetrics(
                cpu_utilization_percent=65.0,
                memory_usage_bytes=843000000.0,
                memory_limit_bytes=1000000000.0,
            )
        }
    )

    anomaly = make_anomaly(
        "astronomy-db",
        "memory_utilization_ratio",
        observed_value=0.843,
    )

    incidents = AnomalyCorrelator().correlate(
        make_report([anomaly], snapshot)
    )

    metrics = [
        item for item in incidents[0].evidence
        if item.source == DiagnosticEvidenceSource.METRIC
    ]

    metric_names = {item.metric_name for item in metrics}

    assert "cpu_utilization_percent" in metric_names
    assert "memory_usage_bytes" in metric_names
    assert "memory_limit_bytes" in metric_names
    assert "memory_utilization_ratio" in metric_names


def test_attaches_matching_service_metrics():
    snapshot = MetricsSnapshot(
        services={
            "frontend": ServiceMetrics(
                request_rate_per_second=120.0,
                error_rate_percent=3.5,
                latency_p95_ms=1500.0,
            )
        }
    )

    anomaly = make_anomaly(
        "frontend",
        "latency_p95_ms",
        resource_type=ResourceType.SERVICE,
    )

    incidents = AnomalyCorrelator().correlate(
        make_report([anomaly], snapshot)
    )

    metric_names = {
        item.metric_name
        for item in incidents[0].evidence
        if item.source == DiagnosticEvidenceSource.METRIC
    }

    assert metric_names == {
        "request_rate_per_second",
        "error_rate_percent",
        "latency_p95_ms",
    }


def test_attaches_health_for_exact_container():
    health = HealthSnapshot(
        overall_status=HealthStatus.UNHEALTHY,
        components={
            "container:astronomy-db": HealthCheck(
                status=HealthStatus.UNHEALTHY,
                message="Container was killed due to OOM",
                details={"oom_killed": True},
            ),
        },
    )

    anomaly = make_anomaly(
        "astronomy-db",
        "memory_utilization_ratio",
    )

    incidents = AnomalyCorrelator().correlate(
        make_report([anomaly]),
        health,
    )

    health_evidence = [
        item for item in incidents[0].evidence
        if item.source == DiagnosticEvidenceSource.HEALTH
    ]

    assert len(health_evidence) == 1
    assert health_evidence[0].observed_value == "unhealthy"
    assert health_evidence[0].details["oom_killed"] is True


def test_does_not_attach_health_from_another_container():
    health = HealthSnapshot(
        components={
            "container:other-container": HealthCheck(
                status=HealthStatus.UNHEALTHY,
            )
        }
    )

    anomaly = make_anomaly(
        "astronomy-db",
        "memory_utilization_ratio",
    )

    incidents = AnomalyCorrelator().correlate(
        make_report([anomaly]),
        health,
    )

    assert all(
        item.source != DiagnosticEvidenceSource.HEALTH
        for item in incidents[0].evidence
    )


def test_service_does_not_receive_unmapped_container_health():
    health = HealthSnapshot(
        components={
            "container:frontend": HealthCheck(
                status=HealthStatus.UNHEALTHY,
            )
        }
    )

    anomaly = make_anomaly(
        "frontend",
        "error_rate_percent",
        resource_type=ResourceType.SERVICE,
    )

    incidents = AnomalyCorrelator().correlate(
        make_report([anomaly]),
        health,
    )

    service_incident = next(
        item
        for item in incidents
        if item.resource_type == ResourceType.SERVICE
    )

    assert all(
        item.source != DiagnosticEvidenceSource.HEALTH
        for item in service_incident.evidence
    )


def test_evidence_is_neutral_before_diagnostic_analysis():
    anomaly = make_anomaly(
        "astronomy-db",
        "memory_utilization_ratio",
    )

    incidents = AnomalyCorrelator().correlate(make_report([anomaly]))

    assert all(
        item.supports_hypothesis is None
        for item in incidents[0].evidence
    )


def test_no_anomalies_returns_empty_list():
    incidents = AnomalyCorrelator().correlate(make_report([]))

    assert incidents == []


def test_includes_unhealthy_container_without_anomaly():
    health = HealthSnapshot(
        overall_status=HealthStatus.UNHEALTHY,
        components={
            "container:frontend": HealthCheck(
                status=HealthStatus.UNHEALTHY,
                message="Healthcheck is failing",
            )
        },
    )

    incidents = AnomalyCorrelator().correlate(
        make_report([]),
        health,
    )

    assert len(incidents) == 1

    incident = incidents[0]
    assert incident.resource_name == "frontend"
    assert incident.anomalies == ()
    assert any(
        item.source == DiagnosticEvidenceSource.HEALTH
        for item in incident.evidence
    )


def test_ignores_unknown_container_health_without_anomaly():
    health = HealthSnapshot(
        components={
            "container:cart": HealthCheck(
                status=HealthStatus.UNKNOWN,
                message="No healthcheck configured",
            )
        }
    )

    incidents = AnomalyCorrelator().correlate(
        make_report([]),
        health,
    )

    assert incidents == []
