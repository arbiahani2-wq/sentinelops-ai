"""Tests for the Executor-Control agent."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from sentinelops.agents.executor_control import ExecutorControlAgent
from sentinelops.models.diagnosis import (
    DiagnosticConfidence,
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
    IncidentHypothesis,
)
from sentinelops.models.execution import (
    ExecutionMode,
    ExecutionReport,
    ExecutionStatus,
)
from sentinelops.models.runbook import (
    RunbookReport,
    RunbookStep,
    RunbookStepType,
)


def make_runbook() -> RunbookReport:
    """Build a minimal runbook for agent tests."""

    anomaly_id = uuid4()

    hypothesis = IncidentHypothesis(
        code="CPU_PRESSURE",
        title="Potential CPU pressure",
        summary="Abnormal CPU utilization detected.",
        confidence=DiagnosticConfidence.HIGH,
        affected_resources=["container:checkout"],
        anomaly_ids=[anomaly_id],
        evidence=[
            DiagnosticEvidence(
                source=DiagnosticEvidenceSource.ANOMALY,
                description="CPU utilization exceeded its threshold.",
                anomaly_id=anomaly_id,
            )
        ],
        recommended_checks=["Inspect CPU utilization."],
    )

    step = RunbookStep(
        step_id="observe_cpu_001",
        title="Inspect CPU utilization",
        step_type=RunbookStepType.OBSERVATION,
        description="Inspect the affected container.",
        instructions=["Check current CPU utilization."],
        expected_results=["CPU utilization is understood."],
    )

    return RunbookReport(
        source_diagnostic_run_id=uuid4(),
        source_detection_run_id=uuid4(),
        hypothesis=hypothesis,
        steps=[step],
    )


def make_execution_report(
    runbook: RunbookReport,
    mode: ExecutionMode,
) -> ExecutionReport:
    """Build a minimal execution report."""

    now = datetime.now(UTC)

    status = (
        ExecutionStatus.DRY_RUN
        if mode == ExecutionMode.DRY_RUN
        else ExecutionStatus.SUCCESS
    )

    return ExecutionReport(
        mode=mode,
        status=status,
        runbook_ids=[runbook.runbook_id],
        started_at=now,
        completed_at=now,
        duration_ms=1.0,
    )


class FakeExecutionEngine:
    """Record calls and return a predefined execution report."""

    def __init__(self, report: ExecutionReport):
        self.report = report
        self.calls = []

    async def execute(
        self,
        runbooks,
        *,
        mode=ExecutionMode.DRY_RUN,
        approvals=None,
    ):
        self.calls.append(
            {
                "runbooks": runbooks,
                "mode": mode,
                "approvals": approvals,
            }
        )
        return self.report


class FakeVerifier:
    """Record verification calls without accessing infrastructure."""

    def __init__(self):
        self.calls = []

    async def verify(self, execution_report, runbooks):
        self.calls.append(
            {
                "execution_report": execution_report,
                "runbooks": runbooks,
            }
        )
        return None


@pytest.mark.asyncio
async def test_dry_run_is_the_default_mode():
    runbook = make_runbook()
    execution = make_execution_report(runbook, ExecutionMode.DRY_RUN)
    engine = FakeExecutionEngine(execution)
    verifier = FakeVerifier()

    agent = ExecutorControlAgent(
        execution_engine=engine,
        verifier=verifier,
    )

    report = await agent.run([runbook])

    assert report.execution_report == execution
    assert report.verification_report is None
    assert len(engine.calls) == 1
    assert engine.calls[0]["mode"] == ExecutionMode.DRY_RUN
    assert verifier.calls == []


@pytest.mark.asyncio
async def test_live_mode_requires_a_verifier_before_execution():
    runbook = make_runbook()
    execution = make_execution_report(runbook, ExecutionMode.LIVE)
    engine = FakeExecutionEngine(execution)

    agent = ExecutorControlAgent(
        execution_engine=engine,
    )

    with pytest.raises(
        ValueError,
        match="LIVE execution requires a post-execution verifier",
    ):
        await agent.run(
            [runbook],
            mode=ExecutionMode.LIVE,
        )

    assert engine.calls == []


@pytest.mark.asyncio
async def test_live_mode_executes_then_calls_verifier():
    runbook = make_runbook()
    execution = make_execution_report(runbook, ExecutionMode.LIVE)
    engine = FakeExecutionEngine(execution)
    verifier = FakeVerifier()

    agent = ExecutorControlAgent(
        execution_engine=engine,
        verifier=verifier,
    )

    report = await agent.run(
        [runbook],
        mode=ExecutionMode.LIVE,
    )

    assert report.execution_report == execution
    assert len(engine.calls) == 1
    assert engine.calls[0]["mode"] == ExecutionMode.LIVE

    assert len(verifier.calls) == 1
    assert verifier.calls[0]["execution_report"] == execution
    assert verifier.calls[0]["runbooks"] == [runbook]
