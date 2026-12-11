"""Tests for post-execution verification models."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from sentinelops.models.health import HealthStatus
from sentinelops.models.verification import (
    ComponentVerificationResult,
    PostExecutionVerificationReport,
    StepVerificationResult,
    VerificationReportStatus,
    VerificationStatus,
)


def make_component(
    key="container:checkout",
    status=HealthStatus.HEALTHY,
):
    return ComponentVerificationResult(
        resource_key=key,
        observed_status=status,
        message=f"Observed status: {status.value}",
        observed_at=datetime.now(UTC),
    )


def make_step_result(
    execution_id,
    runbook_id=None,
    step_id="step_001",
    status=VerificationStatus.VERIFIED,
    components=None,
):
    if components is None:
        components = [make_component()]

    return StepVerificationResult(
        execution_id=execution_id,
        runbook_id=runbook_id or uuid4(),
        step_id=step_id,
        action_ref="restart_service",
        status=status,
        component_checks=components,
        verified_at=datetime.now(UTC),
        summary=f"Verification result: {status.value}",
    )


def make_report(execution_id, results):
    now = datetime.now(UTC)

    return PostExecutionVerificationReport(
        execution_id=execution_id,
        step_results=results,
        started_at=now,
        completed_at=now,
        duration_ms=10.0,
    )


def test_verified_requires_healthy_component_evidence():
    execution_id = uuid4()

    result = make_step_result(execution_id)

    assert result.status == VerificationStatus.VERIFIED
    assert result.component_checks[0].observed_status == HealthStatus.HEALTHY


def test_verified_rejects_unknown_component():
    execution_id = uuid4()

    with pytest.raises(ValidationError, match="every targeted component"):
        make_step_result(
            execution_id,
            components=[make_component(status=HealthStatus.UNKNOWN)],
        )


def test_not_verified_requires_degraded_or_unhealthy_evidence():
    execution_id = uuid4()

    result = make_step_result(
        execution_id,
        status=VerificationStatus.NOT_VERIFIED,
        components=[
            make_component(status=HealthStatus.UNHEALTHY)
        ],
    )

    assert result.status == VerificationStatus.NOT_VERIFIED


def test_not_verified_rejects_only_healthy_evidence():
    execution_id = uuid4()

    with pytest.raises(ValidationError, match="degraded or unhealthy"):
        make_step_result(
            execution_id,
            status=VerificationStatus.NOT_VERIFIED,
            components=[make_component()],
        )


def test_report_rejects_result_from_another_execution():
    execution_id = uuid4()

    result = make_step_result(uuid4())

    with pytest.raises(ValidationError, match="different execution"):
        make_report(execution_id, [result])


def test_report_aggregates_all_verified_results():
    execution_id = uuid4()

    report = make_report(
        execution_id,
        [
            make_step_result(execution_id, step_id="step_001"),
            make_step_result(execution_id, step_id="step_002"),
        ],
    )

    assert report.overall_status == VerificationReportStatus.VERIFIED


def test_report_aggregates_mixed_results_as_partial():
    execution_id = uuid4()

    report = make_report(
        execution_id,
        [
            make_step_result(
                execution_id,
                step_id="step_001",
                status=VerificationStatus.VERIFIED,
            ),
            make_step_result(
                execution_id,
                step_id="step_002",
                status=VerificationStatus.UNKNOWN,
                components=[],
            ),
        ],
    )

    assert report.overall_status == VerificationReportStatus.PARTIAL


def test_report_with_only_skipped_results_is_skipped():
    execution_id = uuid4()

    report = make_report(
        execution_id,
        [
            make_step_result(
                execution_id,
                status=VerificationStatus.SKIPPED,
                components=[],
            )
        ],
    )

    assert report.overall_status == VerificationReportStatus.SKIPPED


def test_report_rejects_duplicate_step_results():
    execution_id = uuid4()
    runbook_id = uuid4()

    first = make_step_result(
        execution_id,
        runbook_id=runbook_id,
        step_id="step_001",
    )
    second = make_step_result(
        execution_id,
        runbook_id=runbook_id,
        step_id="step_001",
    )

    with pytest.raises(ValidationError, match="duplicate step results"):
        make_report(execution_id, [first, second])
