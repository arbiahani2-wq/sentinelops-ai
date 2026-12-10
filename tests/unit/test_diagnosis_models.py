from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from sentinelops.models.anomaly import ResourceType
from sentinelops.models.diagnosis import (
    DiagnosticConfidence,
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
    DiagnosticReport,
    IncidentHypothesis,
)


def make_evidence():
    return DiagnosticEvidence(
        source=DiagnosticEvidenceSource.HEALTH,
        description="Container was killed due to OOM",
        resource_type=ResourceType.CONTAINER,
        resource_name="astronomy-db",
        observed_value=True,
    )


def make_hypothesis():
    return IncidentHypothesis(
        code="MEMORY_PRESSURE",
        title="Possible memory pressure",
        summary="Container memory pressure was observed.",
        confidence=DiagnosticConfidence.HIGH,
        affected_resources=["astronomy-db"],
        evidence=[make_evidence()],
    )


def test_diagnostic_evidence_creation():
    evidence = make_evidence()

    assert evidence.source == DiagnosticEvidenceSource.HEALTH
    assert evidence.resource_name == "astronomy-db"
    assert evidence.supports_hypothesis is None


def test_hypothesis_requires_at_least_one_evidence():
    with pytest.raises(ValidationError):
        IncidentHypothesis(
            code="MEMORY_PRESSURE",
            title="Memory pressure",
            summary="Possible memory issue.",
            confidence=DiagnosticConfidence.LOW,
            evidence=[],
        )


def test_hypothesis_generates_unique_id():
    first = make_hypothesis()
    second = make_hypothesis()

    assert first.hypothesis_id != second.hypothesis_id


def test_diagnostic_report_creation():
    now = datetime.now(UTC)

    report = DiagnosticReport(
        source_run_id=uuid4(),
        started_at=now,
        completed_at=now,
        duration_ms=12.5,
        anomaly_count=1,
        diagnostic_status="findings",
        hypotheses=[make_hypothesis()],
    )

    assert report.agent_name == "diagnostician"
    assert report.anomaly_count == 1
    assert len(report.hypotheses) == 1
    assert report.diagnostic_status == "findings"


def test_diagnostic_report_rejects_negative_duration():
    now = datetime.now(UTC)

    with pytest.raises(ValidationError):
        DiagnosticReport(
            source_run_id=uuid4(),
            started_at=now,
            completed_at=now,
            duration_ms=-1,
            anomaly_count=0,
        )


def test_diagnostic_report_rejects_unknown_fields():
    now = datetime.now(UTC)

    with pytest.raises(ValidationError):
        DiagnosticReport(
            source_run_id=uuid4(),
            started_at=now,
            completed_at=now,
            duration_ms=1,
            anomaly_count=0,
            unexpected_field="invalid",
        )
