"""Tests for the human approval gate."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from sentinelops.models.execution import (
    ApprovalDecision,
    ApprovalOutcome,
)
from sentinelops.remediation.approval_gate import (
    ApprovalExpiredError,
    ApprovalGate,
    ApprovalGateError,
    ApprovalIntentMismatchError,
    ApprovalRejectedError,
    ApprovalReplayError,
    ApprovalRequiredError,
    ApproverNotAuthorizedError,
)
from sentinelops.remediation.executor_registry import ExecutionRequest


class FakeApproverAuthorizer:
    """Test authorizer with a fixed list of trusted identities."""

    def __init__(self, authorized_ids=None):
        self.authorized_ids = set(authorized_ids or {"operator-1"})

    def is_authorized(self, approver_id: str) -> bool:
        return approver_id in self.authorized_ids


def make_request() -> ExecutionRequest:
    return ExecutionRequest(
        execution_id=uuid4(),
        runbook_id=uuid4(),
        step_id="step_001",
        action_ref="restart_service",
        intent_fingerprint="a" * 64,
    )


def make_decision(
    request: ExecutionRequest,
    *,
    outcome: ApprovalOutcome = ApprovalOutcome.APPROVED,
    decided_by: str = "operator-1",
    decided_at: datetime | None = None,
) -> ApprovalDecision:
    return ApprovalDecision(
        execution_id=request.execution_id,
        runbook_id=request.runbook_id,
        step_id=request.step_id,
        action_ref=request.action_ref,
        intent_fingerprint=request.intent_fingerprint,
        outcome=outcome,
        decided_by=decided_by,
        decided_at=decided_at or datetime.now(UTC),
    )


def make_gate(now: datetime | None = None) -> ApprovalGate:
    return ApprovalGate(
        FakeApproverAuthorizer(),
        max_age_seconds=900,
        clock=lambda: now or datetime.now(UTC),
    )


def test_valid_approval_authorizes_exact_request() -> None:
    request = make_request()
    decision = make_decision(request)

    result = make_gate().authorize(
        request,
        decision,
        approval_required=True,
    )

    assert result == decision


def test_missing_approval_is_rejected() -> None:
    with pytest.raises(ApprovalRequiredError):
        make_gate().authorize(
            make_request(),
            None,
            approval_required=True,
        )


def test_approval_not_required_returns_none() -> None:
    result = make_gate().authorize(
        make_request(),
        None,
        approval_required=False,
    )

    assert result is None


def test_unexpected_approval_is_rejected() -> None:
    request = make_request()
    decision = make_decision(request)

    with pytest.raises(ApprovalGateError, match="does not require"):
        make_gate().authorize(
            request,
            decision,
            approval_required=False,
        )


def test_rejected_decision_cannot_authorize_execution() -> None:
    request = make_request()
    decision = make_decision(
        request,
        outcome=ApprovalOutcome.REJECTED,
    )

    with pytest.raises(ApprovalRejectedError):
        make_gate().authorize(
            request,
            decision,
            approval_required=True,
        )


def test_unauthorized_approver_is_rejected() -> None:
    request = make_request()
    decision = make_decision(
        request,
        decided_by="unknown-user",
    )

    with pytest.raises(ApproverNotAuthorizedError):
        make_gate().authorize(
            request,
            decision,
            approval_required=True,
        )


def test_approval_for_another_execution_is_rejected() -> None:
    request = make_request()
    decision = make_decision(
        make_request(),
    )

    with pytest.raises(ApprovalIntentMismatchError):
        make_gate().authorize(
            request,
            decision,
            approval_required=True,
        )


def test_expired_approval_is_rejected() -> None:
    now = datetime.now(UTC)
    request = make_request()
    decision = make_decision(
        request,
        decided_at=now - timedelta(minutes=20),
    )

    with pytest.raises(ApprovalExpiredError, match="expired"):
        make_gate(now).authorize(
            request,
            decision,
            approval_required=True,
        )


def test_future_approval_timestamp_is_rejected() -> None:
    now = datetime.now(UTC)
    request = make_request()
    decision = make_decision(
        request,
        decided_at=now + timedelta(minutes=1),
    )

    with pytest.raises(ApprovalExpiredError, match="future"):
        make_gate(now).authorize(
            request,
            decision,
            approval_required=True,
        )


def test_approval_cannot_be_reused() -> None:
    request = make_request()
    decision = make_decision(request)
    gate = make_gate()

    gate.authorize(
        request,
        decision,
        approval_required=True,
    )

    with pytest.raises(ApprovalReplayError):
        gate.authorize(
            request,
            decision,
            approval_required=True,
        )


def test_invalid_max_age_is_rejected() -> None:
    with pytest.raises(ValueError, match="positive integer"):
        ApprovalGate(
            FakeApproverAuthorizer(),
            max_age_seconds=0,
        )
