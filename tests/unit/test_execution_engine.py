"""Tests for the safe dry-run execution engine."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from sentinelops.models.diagnosis import (
    DiagnosticConfidence,
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
    IncidentHypothesis,
)
from sentinelops.models.execution import (
    ApprovalDecision,
    ApprovalOutcome,
    ExecutionMode,
    ExecutionStatus,
    StepExecutionStatus,
)
from sentinelops.models.runbook import (
    RunbookReport,
    RunbookStatus,
    RunbookStep,
    RunbookStepType,
)
from sentinelops.remediation.action_registry import (
    ActionDefinition,
    ActionRegistry,
)
from sentinelops.remediation.approval_gate import ApprovalGate
from sentinelops.remediation.execution_engine import (
    ExecutionEngine,
    ExecutionEngineError,
)
from sentinelops.remediation.executor_registry import (
    ExecutionRequest,
    ExecutorOutcome,
    ExecutorRegistry,
)


class FakeExecutor:
    """Executor used to prove that dry-run never invokes real operations."""

    def __init__(self):
        self.call_count = 0

    async def execute(
        self,
        request: ExecutionRequest,
    ) -> ExecutorOutcome:
        self.call_count += 1
        return ExecutorOutcome(
            succeeded=True,
            output_summary="Fake operation completed.",
        )


def make_runbook(
    step_type=RunbookStepType.REMEDIATION,
    action_ref="restart_service",
    blockers=None,
):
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
        step_id="cpu_action_001",
        title="Restart affected service",
        step_type=step_type,
        description="Restart the affected service after validation.",
        instructions=["Restart the service after approval."],
        expected_results=["The service is operational."],
        action_ref=action_ref,
    )

    return RunbookReport(
        source_diagnostic_run_id=uuid4(),
        source_detection_run_id=uuid4(),
        hypothesis=hypothesis,
        steps=[step],
        blockers=blockers or [],
    )


def make_engine(
    *,
    register_action=True,
    register_executor=True,
    approval_gate=None,
):
    actions = []

    if register_action:
        actions.append(
            ActionDefinition(
                action_ref="restart_service",
                description="Restart an affected service.",
            )
        )

    action_registry = ActionRegistry(actions)
    executor_registry = ExecutorRegistry(action_registry)
    executor = FakeExecutor()

    if register_executor and register_action:
        executor_registry.register("restart_service", executor)

    return (
        ExecutionEngine(action_registry, executor_registry, approval_gate),
        executor,
    )


@pytest.mark.asyncio
async def test_dry_run_never_invokes_executor():
    engine, executor = make_engine()
    runbook = make_runbook()

    report = await engine.execute([runbook])

    assert report.mode == ExecutionMode.DRY_RUN
    assert report.status == ExecutionStatus.DRY_RUN
    assert len(report.step_results) == 1

    result = report.step_results[0]

    assert result.status == StepExecutionStatus.DRY_RUN
    assert result.action_ref == "restart_service"
    assert result.approval_required is True
    assert len(result.intent_fingerprint) == 64

    # Critical safety assertion: no real executor invocation.
    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_unknown_action_is_blocked():
    engine, executor = make_engine(register_action=False)
    runbook = make_runbook()

    report = await engine.execute([runbook])

    assert report.status == ExecutionStatus.BLOCKED
    assert report.step_results[0].status == StepExecutionStatus.BLOCKED
    assert "unregistered action" in report.step_results[0].error
    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_missing_executor_blocks_trusted_action():
    engine, executor = make_engine(register_executor=False)
    runbook = make_runbook()

    report = await engine.execute([runbook])

    assert report.status == ExecutionStatus.BLOCKED
    assert report.step_results[0].status == StepExecutionStatus.BLOCKED
    assert "No executor is registered" in report.step_results[0].error
    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_blocked_runbook_cannot_be_simulated_as_executable():
    engine, executor = make_engine()
    runbook = make_runbook(
        blockers=["Manual review is required."]
    )

    assert runbook.status == RunbookStatus.BLOCKED

    report = await engine.execute([runbook])

    assert report.status == ExecutionStatus.BLOCKED
    assert report.step_results[0].status == StepExecutionStatus.BLOCKED
    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_observation_step_is_skipped():
    engine, executor = make_engine()
    runbook = make_runbook(
        step_type=RunbookStepType.OBSERVATION,
        action_ref=None,
    )

    report = await engine.execute([runbook])

    assert report.step_results[0].status == StepExecutionStatus.SKIPPED
    assert report.step_results[0].action_ref is None
    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_mixed_runbooks_produce_partial_status():
    engine, executor = make_engine()

    valid_runbook = make_runbook()
    blocked_runbook = make_runbook(
        blockers=["Source diagnosis was degraded."]
    )

    report = await engine.execute(
        [valid_runbook, blocked_runbook]
    )

    assert report.status == ExecutionStatus.PARTIAL

    statuses = [result.status for result in report.step_results]

    assert StepExecutionStatus.DRY_RUN in statuses
    assert StepExecutionStatus.BLOCKED in statuses
    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_empty_runbook_list_is_rejected():
    engine, executor = make_engine()

    with pytest.raises(ExecutionEngineError, match="At least one runbook"):
        await engine.execute([])

    assert executor.call_count == 0


def test_action_fingerprint_is_deterministic():
    runbook = make_runbook()
    step = runbook.steps[0]

    first = ExecutionEngine._fingerprint(runbook, step)
    second = ExecutionEngine._fingerprint(runbook, step)

    assert first == second
    assert len(first) == 64


class FakeApproverAuthorizer:
    """Test authorizer for the live execution tests."""

    def is_authorized(self, approver_id: str) -> bool:
        return approver_id == "operator-1"


def make_live_approval(
    runbook,
    execution_id,
    *,
    outcome=ApprovalOutcome.APPROVED,
    decided_at=None,
):
    step = runbook.steps[0]

    return ApprovalDecision(
        execution_id=execution_id,
        runbook_id=runbook.runbook_id,
        step_id=step.step_id,
        action_ref=step.action_ref,
        intent_fingerprint=ExecutionEngine._fingerprint(runbook, step),
        outcome=outcome,
        decided_by="operator-1",
        decided_at=decided_at or datetime.now(UTC),
    )


@pytest.mark.asyncio
async def test_live_mode_requires_approval_gate():
    engine, executor = make_engine()
    runbook = make_runbook()

    with pytest.raises(ExecutionEngineError, match="ApprovalGate"):
        await engine.execute(
            [runbook],
            mode=ExecutionMode.LIVE,
        )

    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_live_without_approval_does_not_invoke_executor():
    gate = ApprovalGate(FakeApproverAuthorizer())
    engine, executor = make_engine(approval_gate=gate)
    runbook = make_runbook()

    report = await engine.execute(
        [runbook],
        mode=ExecutionMode.LIVE,
    )

    assert report.status == ExecutionStatus.AWAITING_APPROVAL
    assert (
        report.step_results[0].status
        == StepExecutionStatus.AWAITING_APPROVAL
    )
    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_live_with_valid_approval_invokes_fake_executor_once():
    gate = ApprovalGate(FakeApproverAuthorizer())
    engine, executor = make_engine(approval_gate=gate)

    runbook = make_runbook()
    execution_id = uuid4()

    approval = make_live_approval(runbook, execution_id)

    report = await engine.execute(
        [runbook],
        mode=ExecutionMode.LIVE,
        execution_id=execution_id,
        approvals={
            (runbook.runbook_id, runbook.steps[0].step_id): approval
        },
    )

    assert report.status == ExecutionStatus.SUCCESS
    assert report.step_results[0].status == StepExecutionStatus.SUCCEEDED
    assert report.execution_id == execution_id
    assert executor.call_count == 1


@pytest.mark.asyncio
async def test_live_with_rejected_approval_does_not_invoke_executor():
    gate = ApprovalGate(FakeApproverAuthorizer())
    engine, executor = make_engine(approval_gate=gate)

    runbook = make_runbook()
    execution_id = uuid4()

    approval = make_live_approval(
        runbook,
        execution_id,
        outcome=ApprovalOutcome.REJECTED,
    )

    report = await engine.execute(
        [runbook],
        mode=ExecutionMode.LIVE,
        execution_id=execution_id,
        approvals={
            (runbook.runbook_id, runbook.steps[0].step_id): approval
        },
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert (
        report.step_results[0].status
        == StepExecutionStatus.APPROVAL_REJECTED
    )
    assert executor.call_count == 0


@pytest.mark.asyncio
async def test_live_with_expired_approval_does_not_invoke_executor():
    now = datetime.now(UTC)

    gate = ApprovalGate(
        FakeApproverAuthorizer(),
        max_age_seconds=900,
        clock=lambda: now,
    )
    engine, executor = make_engine(approval_gate=gate)

    runbook = make_runbook()
    execution_id = uuid4()

    approval = make_live_approval(
        runbook,
        execution_id,
        decided_at=now - timedelta(minutes=30),
    )

    report = await engine.execute(
        [runbook],
        mode=ExecutionMode.LIVE,
        execution_id=execution_id,
        approvals={
            (runbook.runbook_id, runbook.steps[0].step_id): approval
        },
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.step_results[0].status == StepExecutionStatus.BLOCKED
    assert "expired" in report.step_results[0].error
    assert executor.call_count == 0
