"""Tests for aggregated Executor-Control reports."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from sentinelops.models.execution import (
    ExecutionMode,
    ExecutionReport,
    ExecutionStatus,
)
from sentinelops.models.executor_control import ExecutorControlReport
from sentinelops.models.verification import (
    PostExecutionVerificationReport,
)


def make_execution_report():
    now = datetime.now(UTC)

    return ExecutionReport(
        mode=ExecutionMode.DRY_RUN,
        status=ExecutionStatus.DRY_RUN,
        runbook_ids=[uuid4()],
        started_at=now,
        completed_at=now,
        duration_ms=10.0,
    )


def make_verification_report(execution_id):
    now = datetime.now(UTC)

    return PostExecutionVerificationReport(
        execution_id=execution_id,
        step_results=[],
        started_at=now,
        completed_at=now,
        duration_ms=5.0,
    )


def test_execution_report_without_verification_is_valid():
    execution = make_execution_report()

    report = ExecutorControlReport(
        execution_report=execution,
    )

    assert report.execution_report.execution_id == execution.execution_id
    assert report.verification_report is None


def test_matching_verification_report_is_accepted():
    execution = make_execution_report()
    verification = make_verification_report(execution.execution_id)

    report = ExecutorControlReport(
        execution_report=execution,
        verification_report=verification,
    )

    assert (
        report.verification_report.execution_id
        == execution.execution_id
    )


def test_different_execution_ids_are_rejected():
    execution = make_execution_report()
    verification = make_verification_report(uuid4())

    with pytest.raises(
        ValidationError,
        match="different execution",
    ):
        ExecutorControlReport(
            execution_report=execution,
            verification_report=verification,
        )
