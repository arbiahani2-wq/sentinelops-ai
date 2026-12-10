from sentinelops.diagnostics.analyzer import DiagnosticCandidate
from sentinelops.diagnostics.confidence import DiagnosticConfidenceEvaluator
from sentinelops.models.diagnosis import (
    DiagnosticConfidence,
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
)


def make_evidence(source, metric=None, details=None):
    return DiagnosticEvidence(
        source=source,
        description="Test observation",
        metric_name=metric,
        details=details or {},
    )


def make_candidate(code, evidence):
    return DiagnosticCandidate(
        code=code,
        title="Test hypothesis",
        summary="Test summary",
        affected_resources=("container:test",),
        anomaly_ids=(),
        evidence=tuple(evidence),
        missing_information=(),
        recommended_checks=(),
    )


def test_memory_pressure_with_oom_and_anomaly_is_high():
    candidate = make_candidate(
        "MEMORY_PRESSURE",
        [
            make_evidence(
                DiagnosticEvidenceSource.ANOMALY,
                metric="memory_utilization_ratio",
                details={"detection_method": "threshold"},
            ),
            make_evidence(
                DiagnosticEvidenceSource.HEALTH,
                details={"oom_killed": True},
            ),
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.HIGH
    assert result.evidence[0].supports_hypothesis is True
    assert result.evidence[1].supports_hypothesis is True


def test_memory_anomaly_alone_is_medium():
    candidate = make_candidate(
        "MEMORY_PRESSURE",
        [
            make_evidence(
                DiagnosticEvidenceSource.ANOMALY,
                metric="memory_utilization_ratio",
                details={"detection_method": "threshold"},
            )
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.MEDIUM


def test_oom_without_memory_anomaly_is_medium():
    candidate = make_candidate(
        "MEMORY_PRESSURE",
        [
            make_evidence(
                DiagnosticEvidenceSource.HEALTH,
                details={"oom_killed": True},
            )
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.MEDIUM


def test_cpu_anomaly_is_medium():
    candidate = make_candidate(
        "CPU_PRESSURE",
        [
            make_evidence(
                DiagnosticEvidenceSource.ANOMALY,
                metric="cpu_utilization_percent",
            )
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.MEDIUM


def test_service_error_and_latency_anomalies_are_high():
    candidate = make_candidate(
        "SERVICE_DEGRADATION",
        [
            make_evidence(
                DiagnosticEvidenceSource.ANOMALY,
                metric="error_rate_percent",
            ),
            make_evidence(
                DiagnosticEvidenceSource.ANOMALY,
                metric="latency_p95_ms",
            ),
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.HIGH


def test_single_service_anomaly_is_medium():
    candidate = make_candidate(
        "SERVICE_DEGRADATION",
        [
            make_evidence(
                DiagnosticEvidenceSource.ANOMALY,
                metric="latency_p95_ms",
            )
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.MEDIUM


def test_unhealthy_container_is_medium():
    candidate = make_candidate(
        "CONTAINER_HEALTH_DEGRADATION",
        [
            make_evidence(
                DiagnosticEvidenceSource.HEALTH,
                details={"health_status": "unhealthy"},
            )
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.MEDIUM
    assert result.evidence[0].supports_hypothesis is True


def test_degraded_container_is_low():
    candidate = make_candidate(
        "CONTAINER_HEALTH_DEGRADATION",
        [
            make_evidence(
                DiagnosticEvidenceSource.HEALTH,
                details={"health_status": "degraded"},
            )
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.LOW


def test_unknown_hypothesis_is_low():
    candidate = make_candidate(
        "UNCLASSIFIED_ANOMALY",
        [
            make_evidence(
                DiagnosticEvidenceSource.ANOMALY,
                metric="custom_metric",
            )
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.LOW


def test_metric_context_does_not_increase_confidence():
    candidate = make_candidate(
        "CPU_PRESSURE",
        [
            make_evidence(
                DiagnosticEvidenceSource.METRIC,
                metric="cpu_utilization_percent",
            )
        ],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.LOW
    assert result.evidence[0].supports_hypothesis is None


def test_candidate_without_evidence_is_rejected():
    candidate = make_candidate("MEMORY_PRESSURE", [])

    import pytest

    with pytest.raises(ValueError, match="no diagnostic evidence"):
        DiagnosticConfidenceEvaluator().evaluate([candidate])


def test_multiple_candidates_produce_multiple_hypotheses():
    candidates = [
        make_candidate(
            "CPU_PRESSURE",
            [
                make_evidence(
                    DiagnosticEvidenceSource.ANOMALY,
                    metric="cpu_utilization_percent",
                )
            ],
        ),
        make_candidate(
            "UNCLASSIFIED_ANOMALY",
            [
                make_evidence(
                    DiagnosticEvidenceSource.ANOMALY,
                    metric="custom_metric",
                )
            ],
        ),
    ]

    results = DiagnosticConfidenceEvaluator().evaluate(candidates)

    assert len(results) == 2
    assert results[0].code == "CPU_PRESSURE"
    assert results[1].code == "UNCLASSIFIED_ANOMALY"


def test_zscore_memory_anomaly_is_not_classified_as_memory_pressure():
    evidence = make_evidence(
        DiagnosticEvidenceSource.ANOMALY,
        metric="memory_utilization_ratio",
        details={"detection_method": "z_score"},
    )

    candidate = make_candidate(
        "MEMORY_USAGE_ANOMALY",
        [evidence],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.code == "MEMORY_USAGE_ANOMALY"
    assert result.confidence == DiagnosticConfidence.MEDIUM
    assert result.evidence[0].supports_hypothesis is True


def test_zscore_anomaly_does_not_support_memory_pressure():
    evidence = make_evidence(
        DiagnosticEvidenceSource.ANOMALY,
        metric="memory_utilization_ratio",
        details={"detection_method": "z_score"},
    )

    candidate = make_candidate(
        "MEMORY_PRESSURE",
        [evidence],
    )

    result = DiagnosticConfidenceEvaluator().evaluate([candidate])[0]

    assert result.confidence == DiagnosticConfidence.LOW
    assert result.evidence[0].supports_hypothesis is False
