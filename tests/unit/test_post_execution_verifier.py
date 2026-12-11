"""Tests for the post-execution verifier."""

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
    ExecutionReport,
    ExecutionStatus,
    StepExecutionResult,
    StepExecutionStatus,
)
from sentinelops.models.health import (
    HealthCheck,
    HealthSnapshot,
    HealthStatus,
)
from sentinelops.models.runbook import (
    RunbookReport,
    RunbookStep,
    RunbookStepType,
)
from sentinelops.models.verification import (
    VerificationReportStatus,
    VerificationStatus,
)
from sentinelops.remediation.post_execution_verifier import (
    PostExecutionVerifier,
)

RESOURCE = "container:checkout"
FINGERPRINT = "a" * 64


class FakeHealthProvider:
    """Returns a predefined health snapshot or raises an error."""

    def __init__(self, snapshot=None, error=None):
        self.snapshot = snapshot
        self.error = error
        self.call_count = 0

    async def collect(self) -> HealthSnapshot:
        self.call_count += 1

        if self.error is not None:
            raise self.error

        return self.snapshot


def make_runbook(affected_resources=None):
    anomaly_id = uuid4()

    hypothesis = IncidentHypothesis(
        code="CPU_PRESSURE",
        title="Potential CPU pressure",
        summary="Abnormal CPU utilization detected.",
        confidence=DiagnosticConfidence.HIGH,
        affected_resources=(
            affected_resources
            if affected_resources is not None
            else [RESOURCE]
        ),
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
        step_type=RunbookStepType.REMEDIATION,
        description="Restart the affected service.",
        instructions=["Restart after approval."],
        expected_results=["The service is operational."],
        action_ref="restart_service",
    )

    return RunbookReport(
        source_diagnostic_run_id=uuid4(),
        source_detection_run_id=uuid4(),
        hypothesis=hypothesis,
        steps=[step],
    )


def make_execution_report(
    runbook,
    *,
    mode=ExecutionMode.LIVE,
    step_status=StepExecutionStatus.SUCCEEDED,
    now=None,
):
    now = now or datetime.now(UTC)
    execution_id = uuid4()

    decision = None

    if step_status == StepExecutionStatus.SUCCEEDED:
        decision = ApprovalDecision(
            execution_id=execution_id,
            runbook_id=runbook.runbook_id,
            step_id="cpu_action_001",
            action_ref="restart_service",
            intent_fingerprint=FINGERPRINT,
            outcome=ApprovalOutcome.APPROVED,
            decided_by="operator-1",
            decided_at=now - timedelta(seconds=10),
        )

    result_kwargs = {
        "runbook_id": runbook.runbook_id,
        "step_id": "cpu_action_001",
        "action_ref": "restart_service",
        "intent_fingerprint": FINGERPRINT,
        "status": step_status,
        "approval_required": True,
    }

    if step_status == StepExecutionStatus.SUCCEEDED:
        result_kwargs.update(
            approval_decision=decision,
            started_at=now - timedelta(seconds=2),
            completed_at=now - timedelta(seconds=1),
            duration_ms=100.0,
        )

    if step_status == StepExecutionStatus.FAILED:
        result_kwargs["error"] = "Synthetic executor failure."

    result = StepExecutionResult(**result_kwargs)

    if mode == ExecutionMode.DRY_RUN:
        status = ExecutionStatus.DRY_RUN
    elif step_status == StepExecutionStatus.SUCCEEDED:
        status = ExecutionStatus.SUCCESS
    else:
        status = ExecutionStatus.FAILED

    return ExecutionReport(
        execution_id=execution_id,
        mode=mode,
        status=status,
        runbook_ids=[runbook.runbook_id],
        step_results=[result],
        started_at=now - timedelta(seconds=5),
        completed_at=now,
        duration_ms=200.0,
        error=(
            "Synthetic execution failure."
            if status == ExecutionStatus.FAILED
            else None
        ),
    )


def make_snapshot(status, *, collected_at=None, checked_at=None):
    now = datetime.now(UTC)

    return HealthSnapshot(
        collected_at=collected_at or now,
        overall_status=status,
        components={
            RESOURCE: HealthCheck(
                status=status,
                message=f"Container status: {status.value}",
                checked_at=checked_at or now,
            )
        },
    )


@pytest.mark.asyncio
async def test_healthy_resource_is_verified():
    now = datetime.now(UTC)
    runbook = make_runbook()
    execution = make_execution_report(runbook, now=now)

    provider = FakeHealthProvider(
        make_snapshot(
            HealthStatus.HEALTHY,
            collected_at=now,
            checked_at=now,
        )
    )

    verifier = PostExecutionVerifier(
        provider,
        clock=lambda: now,
    )

    report = await verifier.verify(execution, [runbook])

    assert report.execution_id == execution.execution_id
    assert report.overall_status == VerificationReportStatus.VERIFIED
    assert report.step_results[0].status == VerificationStatus.VERIFIED
    assert provider.call_count == 1


@pytest.mark.asyncio
async def test_unhealthy_resource_is_not_verified():
    now = datetime.now(UTC)
    runbook = make_runbook()
    execution = make_execution_report(runbook, now=now)

    provider = FakeHealthProvider(
        make_snapshot(
            HealthStatus.UNHEALTHY,
            collected_at=now,
            checked_at=now,
        )
    )

    verifier = PostExecutionVerifier(provider, clock=lambda: now)
    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.NOT_VERIFIED
    assert report.overall_status == VerificationReportStatus.NOT_VERIFIED


@pytest.mark.asyncio
async def test_degraded_resource_is_not_verified():
    now = datetime.now(UTC)
    runbook = make_runbook()
    execution = make_execution_report(runbook, now=now)

    provider = FakeHealthProvider(
        make_snapshot(
            HealthStatus.DEGRADED,
            collected_at=now,
            checked_at=now,
        )
    )

    verifier = PostExecutionVerifier(provider, clock=lambda: now)
    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.NOT_VERIFIED


@pytest.mark.asyncio
async def test_unknown_health_is_not_considered_verified():
    now = datetime.now(UTC)
    runbook = make_runbook()
    execution = make_execution_report(runbook, now=now)

    provider = FakeHealthProvider(
        make_snapshot(
            HealthStatus.UNKNOWN,
            collected_at=now,
            checked_at=now,
        )
    )

    verifier = PostExecutionVerifier(provider, clock=lambda: now)
    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.UNKNOWN


@pytest.mark.asyncio
async def test_missing_resource_is_unknown():
    now = datetime.now(UTC)
    runbook = make_runbook()
    execution = make_execution_report(runbook, now=now)

    provider = FakeHealthProvider(
        HealthSnapshot(
            collected_at=now,
            overall_status=HealthStatus.HEALTHY,
            components={},
        )
    )

    verifier = PostExecutionVerifier(provider, clock=lambda: now)
    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.UNKNOWN


@pytest.mark.asyncio
async def test_stale_snapshot_is_unknown():
    now = datetime.now(UTC)
    runbook = make_runbook()
    execution = make_execution_report(runbook, now=now)
    stale_time = now - timedelta(minutes=10)

    provider = FakeHealthProvider(
        make_snapshot(
            HealthStatus.HEALTHY,
            collected_at=stale_time,
            checked_at=stale_time,
        )
    )

    verifier = PostExecutionVerifier(
        provider,
        max_snapshot_age_seconds=120,
        clock=lambda: now,
    )

    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.UNKNOWN
    assert "stale" in report.step_results[0].summary.lower()


@pytest.mark.asyncio
async def test_health_collection_failure_is_unknown():
    now = datetime.now(UTC)
    runbook = make_runbook()
    execution = make_execution_report(runbook, now=now)

    provider = FakeHealthProvider(
        error=RuntimeError("Synthetic health collection failure.")
    )

    verifier = PostExecutionVerifier(provider, clock=lambda: now)
    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.UNKNOWN
    assert report.error is not None
    assert "Synthetic health collection failure" in report.error


@pytest.mark.asyncio
async def test_dry_run_is_skipped_without_health_collection():
    now = datetime.now(UTC)
    runbook = make_runbook()

    execution = make_execution_report(
        runbook,
        mode=ExecutionMode.DRY_RUN,
        step_status=StepExecutionStatus.DRY_RUN,
        now=now,
    )

    provider = FakeHealthProvider()
    verifier = PostExecutionVerifier(
        provider,
        clock=lambda: now,
    )

    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.SKIPPED
    assert report.overall_status == VerificationReportStatus.SKIPPED
    assert provider.call_count == 0


@pytest.mark.asyncio
async def test_failed_execution_is_skipped():
    now = datetime.now(UTC)
    runbook = make_runbook()

    execution = make_execution_report(
        runbook,
        step_status=StepExecutionStatus.FAILED,
        now=now,
    )

    provider = FakeHealthProvider()
    verifier = PostExecutionVerifier(provider, clock=lambda: now)

    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.SKIPPED
    assert provider.call_count == 0


@pytest.mark.asyncio
async def test_missing_source_runbook_is_unknown():
    now = datetime.now(UTC)
    runbook = make_runbook()
    execution = make_execution_report(runbook, now=now)

    provider = FakeHealthProvider()
    verifier = PostExecutionVerifier(provider, clock=lambda: now)

    report = await verifier.verify(execution, [])

    assert report.step_results[0].status == VerificationStatus.UNKNOWN
    assert provider.call_count == 1


@pytest.mark.asyncio
async def test_no_affected_resources_is_unknown():
    now = datetime.now(UTC)
    runbook = make_runbook(affected_resources=[])
    execution = make_execution_report(runbook, now=now)

    provider = FakeHealthProvider(
        make_snapshot(
            HealthStatus.HEALTHY,
            collected_at=now,
            checked_at=now,
        )
    )

    verifier = PostExecutionVerifier(provider, clock=lambda: now)
    report = await verifier.verify(execution, [runbook])

    assert report.step_results[0].status == VerificationStatus.UNKNOWN
