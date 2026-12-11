"""Tests for Executor-Control execution models."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from sentinelops.models.execution import (
    ApprovalDecision,
    ApprovalOutcome,
    ExecutionMode,
    ExecutionReport,
    ExecutionStatus,
    StepExecutionResult,
    StepExecutionStatus,
)

FINGERPRINT = "a" * 64


def make_approval(
    execution_id=None,
    runbook_id=None,
    step_id="step_001",
    action_ref="restart_service",
    fingerprint=FINGERPRINT,
    outcome=ApprovalOutcome.APPROVED,
):
    return ApprovalDecision(
        execution_id=execution_id or uuid4(),
        runbook_id=runbook_id or uuid4(),
        step_id=step_id,
        action_ref=action_ref,
        intent_fingerprint=fingerprint,
        outcome=outcome,
        decided_by="operator",
        decided_at=datetime.now(UTC),
    )


def make_step_result(
    runbook_id,
    status=StepExecutionStatus.AWAITING_APPROVAL,
    approval_required=True,
    approval_decision=None,
):
    return StepExecutionResult(
        runbook_id=runbook_id,
        step_id="step_001",
        action_ref="restart_service",
        intent_fingerprint=FINGERPRINT,
        status=status,
        approval_required=approval_required,
        approval_decision=approval_decision,
    )


def test_approval_decision_is_immutable():
    decision = make_approval()

    with pytest.raises(ValidationError):
        decision.outcome = ApprovalOutcome.REJECTED


def test_pending_approval_requires_explicit_approval_requirement():
    runbook_id = uuid4()

    with pytest.raises(ValidationError, match="approval_required"):
        make_step_result(
            runbook_id,
            approval_required=False,
        )


def test_successful_protected_action_requires_approval():
    with pytest.raises(ValidationError, match="explicit human approval"):
        make_step_result(
            uuid4(),
            status=StepExecutionStatus.SUCCEEDED,
        )


def test_successful_action_accepts_matching_approval():
    execution_id = uuid4()
    runbook_id = uuid4()

    decision = make_approval(
        execution_id=execution_id,
        runbook_id=runbook_id,
    )

    result = make_step_result(
        runbook_id,
        status=StepExecutionStatus.SUCCEEDED,
        approval_decision=decision,
    )

    assert result.approval_decision.outcome == ApprovalOutcome.APPROVED


def test_rejected_action_cannot_be_marked_successful():
    execution_id = uuid4()
    runbook_id = uuid4()

    decision = make_approval(
        execution_id=execution_id,
        runbook_id=runbook_id,
        outcome=ApprovalOutcome.REJECTED,
    )

    with pytest.raises(ValidationError, match="explicit human approval"):
        make_step_result(
            runbook_id,
            status=StepExecutionStatus.SUCCEEDED,
            approval_decision=decision,
        )


def test_approval_cannot_be_reused_for_another_action():
    runbook_id = uuid4()

    decision = make_approval(
        runbook_id=runbook_id,
        action_ref="restart_service",
    )

    with pytest.raises(ValidationError, match="does not match"):
        StepExecutionResult(
            runbook_id=runbook_id,
            step_id="step_001",
            action_ref="delete_database",
            intent_fingerprint=FINGERPRINT,
            status=StepExecutionStatus.SUCCEEDED,
            approval_required=True,
            approval_decision=decision,
        )


def test_execution_report_rejects_approval_from_another_execution():
    execution_id = uuid4()
    runbook_id = uuid4()

    decision = make_approval(
        execution_id=uuid4(),
        runbook_id=runbook_id,
    )

    result = make_step_result(
        runbook_id,
        status=StepExecutionStatus.SUCCEEDED,
        approval_decision=decision,
    )

    with pytest.raises(ValidationError, match="different execution"):
        ExecutionReport(
            execution_id=execution_id,
            mode=ExecutionMode.LIVE,
            status=ExecutionStatus.SUCCESS,
            runbook_ids=[runbook_id],
            step_results=[result],
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            duration_ms=10.0,
        )


def test_dry_run_report_rejects_live_mode():
    with pytest.raises(ValidationError, match="dry-run execution mode"):
        ExecutionReport(
            mode=ExecutionMode.LIVE,
            status=ExecutionStatus.DRY_RUN,
            runbook_ids=[uuid4()],
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            duration_ms=10.0,
        )
