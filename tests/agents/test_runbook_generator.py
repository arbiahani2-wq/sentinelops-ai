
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
    RunbookRiskLevel,
    RunbookStatus,
    RunbookStep,
    RunbookStepType,
)
from sentinelops.remediation.action_registry import (
    ActionDefinition,
    ActionRegistry,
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


class ActionAwareCatalog:
    """Catalog used to test action registry integration."""

    def get_template(self, hypothesis_code):
        return hypothesis_code

    def build_steps(self, hypothesis_code):
        if hypothesis_code == "CPU_PRESSURE":
            return [
                RunbookStep(
                    step_id="cpu_action_001",
                    title="Restart service",
                    step_type=RunbookStepType.REMEDIATION,
                    description="Restart the affected service.",
                    instructions=["Restart the service after approval."],
                    expected_results=["The service is operational."],
                    risk_level=RunbookRiskLevel.MEDIUM,
                    action_ref="restart_service",
                )
            ]

        return [
            RunbookStep(
                step_id="memory_observation_001",
                title="Inspect memory",
                step_type=RunbookStepType.OBSERVATION,
                description="Inspect memory utilization.",
                instructions=["Review memory metrics."],
                expected_results=["Memory utilization is documented."],
            )
        ]


@pytest.mark.asyncio
async def test_unregistered_action_blocks_only_affected_runbook():
    agent = RunbookGeneratorAgent(catalog=ActionAwareCatalog())

    report = make_diagnostic_report(
        [
            make_hypothesis("MEMORY_PRESSURE"),
            make_hypothesis("CPU_PRESSURE"),
        ]
    )

    runbooks = await agent.run(report)

    assert len(runbooks) == 2

    assert runbooks[0].status == RunbookStatus.READY_FOR_REVIEW
    assert runbooks[0].blockers == []

    assert runbooks[1].status == RunbookStatus.BLOCKED
    assert any(
        "restart_service" in blocker
        for blocker in runbooks[1].blockers
    )


@pytest.mark.asyncio
async def test_registered_action_is_accepted_by_generator():
    registry = ActionRegistry(
        [
            ActionDefinition(
                action_ref="restart_service",
                description="Restart an affected service.",
            )
        ]
    )

    agent = RunbookGeneratorAgent(
        catalog=ActionAwareCatalog(),
        action_registry=registry,
    )

    report = make_diagnostic_report(
        [make_hypothesis("CPU_PRESSURE")]
    )

    runbooks = await agent.run(report)

    assert len(runbooks) == 1
    assert runbooks[0].status == RunbookStatus.READY_FOR_REVIEW
    assert runbooks[0].steps[0].action_ref == "restart_service"
    assert runbooks[0].human_approval_required is True
