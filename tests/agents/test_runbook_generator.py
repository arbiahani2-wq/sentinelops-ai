
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from sentinelops.agents.runbook_generator import (
    RunbookGeneratorAgent,
    RunbookGeneratorAgentError,
)
from sentinelops.models.diagnosis import (
    DiagnosticConfidence,
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
    DiagnosticReport,
    IncidentHypothesis,
)
from sentinelops.models.runbook import (
    RunbookStatus,
)


def make_hypothesis(
    code: str = "MEMORY_PRESSURE",
) -> IncidentHypothesis:
    """Build a valid diagnostic hypothesis for testing."""

    anomaly_id = uuid4()

    return IncidentHypothesis(
        code=code,
        title="Potential memory pressure",
        summary="Abnormal memory utilization was detected.",
        confidence=DiagnosticConfidence.HIGH,
        affected_resources=["container:checkout"],
        anomaly_ids=[anomaly_id],
        evidence=[
            DiagnosticEvidence(
                source=DiagnosticEvidenceSource.ANOMALY,
                description="Memory utilization exceeded its threshold.",
                anomaly_id=anomaly_id,
            )
        ],
        recommended_checks=[
            "Inspect container memory metrics.",
        ],
    )


def make_diagnostic_report(
    hypotheses: list[IncidentHypothesis],
    diagnostic_status: str = "findings",
    execution_status: str = "success",
) -> DiagnosticReport:
    """Build a diagnostic report with valid execution metadata."""

    now = datetime.now(UTC)

    return DiagnosticReport(
        source_run_id=uuid4(),
        execution_status=execution_status,
        diagnostic_status=diagnostic_status,
        started_at=now,
        completed_at=now,
        duration_ms=10.0,
        anomaly_count=sum(len(item.anomaly_ids) for item in hypotheses),
        hypotheses=hypotheses,
    )


@pytest.mark.asyncio
async def test_generates_one_runbook_per_hypothesis():
    agent = RunbookGeneratorAgent()

    report = make_diagnostic_report(
        [
            make_hypothesis("MEMORY_PRESSURE"),
            make_hypothesis("CPU_PRESSURE"),
        ]
    )

    runbooks = await agent.run(report)

    assert len(runbooks) == 2
    assert runbooks[0].hypothesis.code == "MEMORY_PRESSURE"
    assert runbooks[1].hypothesis.code == "CPU_PRESSURE"


@pytest.mark.asyncio
async def test_preserves_source_run_ids():
    agent = RunbookGeneratorAgent()

    report = make_diagnostic_report([make_hypothesis()])

    runbook = (await agent.run(report))[0]

    assert runbook.source_diagnostic_run_id == report.run_id
    assert runbook.source_detection_run_id == report.source_run_id


@pytest.mark.asyncio
async def test_generates_steps_from_catalog():
    agent = RunbookGeneratorAgent()

    report = make_diagnostic_report([make_hypothesis()])

    runbook = (await agent.run(report))[0]

    assert len(runbook.steps) == 3
    assert runbook.status == RunbookStatus.READY_FOR_REVIEW


@pytest.mark.asyncio
async def test_preserves_anomaly_references():
    agent = RunbookGeneratorAgent()

    hypothesis = make_hypothesis()
    report = make_diagnostic_report([hypothesis])

    runbook = (await agent.run(report))[0]

    for step in runbook.steps:
        assert step.related_anomaly_ids == hypothesis.anomaly_ids


@pytest.mark.asyncio
async def test_no_anomalies_returns_empty_list():
    agent = RunbookGeneratorAgent()

    report = make_diagnostic_report(
        [],
        diagnostic_status="no_anomalies",
    )

    assert await agent.run(report) == []


@pytest.mark.asyncio
async def test_inconclusive_diagnosis_returns_empty_list():
    agent = RunbookGeneratorAgent()

    report = make_diagnostic_report(
        [],
        diagnostic_status="inconclusive",
    )

    assert await agent.run(report) == []


@pytest.mark.asyncio
async def test_unknown_hypothesis_produces_blocked_runbook():
    agent = RunbookGeneratorAgent()

    report = make_diagnostic_report(
        [make_hypothesis("UNKNOWN_FUTURE_CODE")]
    )

    runbook = (await agent.run(report))[0]

    assert runbook.status == RunbookStatus.BLOCKED
    assert runbook.steps == []
    assert runbook.blockers


@pytest.mark.asyncio
async def test_degraded_diagnosis_produces_blocked_runbook():
    agent = RunbookGeneratorAgent()

    report = make_diagnostic_report(
        [make_hypothesis()],
        execution_status="degraded",
    )

    runbook = (await agent.run(report))[0]

    assert runbook.status == RunbookStatus.BLOCKED
    assert runbook.blockers


@pytest.mark.asyncio
async def test_findings_without_hypotheses_raises_error():
    agent = RunbookGeneratorAgent()

    report = make_diagnostic_report(
        [],
        diagnostic_status="findings",
    )

    with pytest.raises(RunbookGeneratorAgentError):
        await agent.run(report)
