from uuid import uuid4

from sentinelops.models.diagnosis import (
    DiagnosticConfidence,
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
    IncidentHypothesis,
)
from sentinelops.models.runbook import (
    RunbookReport,
    RunbookRiskLevel,
    RunbookStep,
    RunbookStepType,
)


def make_hypothesis():
    return IncidentHypothesis(
        code="MEMORY_PRESSURE",
        title="Potential memory pressure",
        summary="Abnormal memory utilization detected.",
        confidence=DiagnosticConfidence.HIGH,
        evidence=[
            DiagnosticEvidence(
                source=DiagnosticEvidenceSource.ANOMALY,
                description="Memory utilization exceeded its threshold.",
            )
        ],
    )


def make_step(
    step_type=RunbookStepType.OBSERVATION,
    risk_level=RunbookRiskLevel.LOW,
    action_ref=None,
):
    return RunbookStep(
        step_id="memory_test",
        title="Inspect memory",
        step_type=step_type,
        description="Inspect container memory utilization.",
        instructions=["Retrieve memory metrics."],
        expected_results=["Memory utilization is documented."],
        risk_level=risk_level,
        action_ref=action_ref,
    )


def make_report(step, human_approval_required=False):
    return RunbookReport(
        source_diagnostic_run_id=uuid4(),
        source_detection_run_id=uuid4(),
        hypothesis=make_hypothesis(),
        steps=[step],
        human_approval_required=human_approval_required,
    )


def test_preserves_report_level_human_approval():
    report = make_report(
        step=make_step(),
        human_approval_required=True,
    )

    assert report.human_approval_required is True


def test_requires_approval_for_high_risk_remediation():
    step = make_step(
        step_type=RunbookStepType.REMEDIATION,
        risk_level=RunbookRiskLevel.HIGH,
        action_ref="restart_service",
    )

    report = make_report(step)

    assert step.requires_human_approval is True
    assert report.human_approval_required is True


def test_low_risk_remediation_requires_human_approval():
    step = make_step(
        step_type=RunbookStepType.REMEDIATION,
        risk_level=RunbookRiskLevel.LOW,
        action_ref="restart_service",
    )

    assert step.requires_human_approval is True


def test_low_risk_rollback_requires_human_approval():
    step = make_step(
        step_type=RunbookStepType.ROLLBACK,
        risk_level=RunbookRiskLevel.LOW,
        action_ref="restore_service",
    )

    assert step.requires_human_approval is True
