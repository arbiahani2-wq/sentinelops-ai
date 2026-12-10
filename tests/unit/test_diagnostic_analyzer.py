from datetime import UTC, datetime

from sentinelops.diagnostics.analyzer import DiagnosticAnalyzer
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


def make_anomaly(resource, metric, resource_type=ResourceType.CONTAINER):
    return Anomaly(
        resource_type=resource_type,
        resource_name=resource,
        metric_name=metric,
        observed_value=80.0,
        detection_method=DetectionMethod.THRESHOLD,
        severity=AnomalySeverity.MEDIUM,
        message=f"{metric} is abnormal",
    )


def make_incident(anomalies, health=None):
    now = datetime.now(UTC)

    report = AnomalyDetectionReport(
        started_at=now,
        completed_at=now,
        duration_ms=1.0,
        metrics_snapshot=__import__(
            "sentinelops.models.metrics",
            fromlist=["MetricsSnapshot"],
        ).MetricsSnapshot(),
        anomalies=anomalies,
    )

    incidents = AnomalyCorrelator().correlate(report, health)

    return incidents


def test_analyzes_memory_pressure():
    incident = make_incident([
        make_anomaly("astronomy-db", "memory_utilization_ratio")
    ])

    candidates = DiagnosticAnalyzer().analyze(incident)

    assert len(candidates) == 1
    assert candidates[0].code == "MEMORY_PRESSURE"
    assert candidates[0].affected_resources == (
        "container:astronomy-db",
    )


def test_oom_event_generates_memory_pressure_hypothesis():
    health = HealthSnapshot(
        components={
            "container:astronomy-db": HealthCheck(
                status=HealthStatus.UNHEALTHY,
                details={"oom_killed": True},
            )
        }
    )

    incident = make_incident(
        [make_anomaly("astronomy-db", "cpu_utilization_percent")],
        health,
    )

    candidates = DiagnosticAnalyzer().analyze(incident)

    codes = {candidate.code for candidate in candidates}

    assert "MEMORY_PRESSURE" in codes
    assert "CPU_PRESSURE" in codes

    memory_candidate = next(
        item for item in candidates
        if item.code == "MEMORY_PRESSURE"
    )

    assert any(
        evidence.source == DiagnosticEvidenceSource.HEALTH
        for evidence in memory_candidate.evidence
    )


def test_analyzes_cpu_pressure():
    incident = make_incident([
        make_anomaly("astronomy-db", "cpu_utilization_percent")
    ])

    candidates = DiagnosticAnalyzer().analyze(incident)

    assert [item.code for item in candidates] == ["CPU_PRESSURE"]


def test_analyzes_service_degradation():
    incident = make_incident([
        make_anomaly(
            "frontend",
            "error_rate_percent",
            ResourceType.SERVICE,
        ),
        make_anomaly(
            "frontend",
            "latency_p95_ms",
            ResourceType.SERVICE,
        ),
    ])

    candidates = DiagnosticAnalyzer().analyze(incident)

    assert len(candidates) == 1
    assert candidates[0].code == "SERVICE_DEGRADATION"
    assert len(candidates[0].anomaly_ids) == 2


def test_analyzes_container_health_degradation():
    health = HealthSnapshot(
        components={
            "container:checkout": HealthCheck(
                status=HealthStatus.UNHEALTHY,
                message="Healthcheck is failing",
            )
        }
    )

    incident = make_incident([
        make_anomaly("checkout", "cpu_utilization_percent")
    ], health)

    candidates = DiagnosticAnalyzer().analyze(incident)

    codes = {candidate.code for candidate in candidates}

    assert "CPU_PRESSURE" in codes
    assert "CONTAINER_HEALTH_DEGRADATION" in codes


def test_unknown_metric_is_not_discarded():
    incident = make_incident([
        make_anomaly("astronomy-db", "custom_metric")
    ])

    candidates = DiagnosticAnalyzer().analyze(incident)

    assert len(candidates) == 1
    assert candidates[0].code == "UNCLASSIFIED_ANOMALY"
    assert len(candidates[0].evidence) == 1


def test_analyzer_does_not_invent_findings():
    candidates = DiagnosticAnalyzer().analyze([])

    assert candidates == []


def test_memory_candidate_does_not_include_unrelated_cpu_evidence():
    incident = make_incident([
        make_anomaly("astronomy-db", "memory_utilization_ratio"),
        make_anomaly("astronomy-db", "cpu_utilization_percent"),
    ])

    candidates = DiagnosticAnalyzer().analyze(incident)

    memory_candidate = next(
        item for item in candidates
        if item.code == "MEMORY_PRESSURE"
    )

    assert all(
        evidence.metric_name != "cpu_utilization_percent"
        for evidence in memory_candidate.evidence
    )


def test_zscore_memory_anomaly_is_not_memory_pressure():
    anomaly = make_anomaly(
        "image-provider",
        "memory_utilization_ratio",
    ).model_copy(
        update={
            "detection_method": DetectionMethod.Z_SCORE,
            "observed_value": 0.107,
            "score": 4.46,
        }
    )

    incidents = make_incident([anomaly])
    candidates = DiagnosticAnalyzer().analyze(incidents)

    codes = {candidate.code for candidate in candidates}

    assert "MEMORY_USAGE_ANOMALY" in codes
    assert "MEMORY_PRESSURE" not in codes


def test_threshold_memory_anomaly_generates_memory_pressure():
    anomaly = make_anomaly(
        "astronomy-db",
        "memory_utilization_ratio",
    )

    candidates = DiagnosticAnalyzer().analyze(
        make_incident([anomaly])
    )

    assert [item.code for item in candidates] == [
        "MEMORY_PRESSURE"
    ]


def test_unhealthy_container_without_anomaly_generates_diagnosis():
    health = HealthSnapshot(
        components={
            "container:frontend": HealthCheck(
                status=HealthStatus.UNHEALTHY,
                message="Healthcheck is failing",
            )
        }
    )

    incidents = make_incident([], health)
    candidates = DiagnosticAnalyzer().analyze(incidents)

    assert len(candidates) == 1
    assert candidates[0].code == "CONTAINER_HEALTH_DEGRADATION"
    assert candidates[0].anomaly_ids == ()
