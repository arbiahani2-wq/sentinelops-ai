
from datetime import UTC, datetime

import pytest

from sentinelops.agents.diagnostician import DiagnosticianAgent
from sentinelops.agents.runbook_generator import RunbookGeneratorAgent
from sentinelops.models.agent import AnomalyDetectionReport
from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
)
from sentinelops.models.runbook import RunbookStatus


def build_anomaly_report(
    execution_status: str = "success",
    include_anomalies: bool = True,
) -> AnomalyDetectionReport:
    """Build synthetic Agent 1 output using the real Pydantic contract."""

    now = datetime.now(UTC)
    anomalies = []

    if include_anomalies:
        anomalies = [
            Anomaly(
                resource_type=ResourceType.CONTAINER,
                resource_name="checkout",
                metric_name="memory_utilization_ratio",
                observed_value=0.95,
                expected_value=0.75,
                threshold_value=0.90,
                detection_method=DetectionMethod.THRESHOLD,
                severity=AnomalySeverity.HIGH,
                message="Container memory utilization exceeded 90%.",
            ),
            Anomaly(
                resource_type=ResourceType.CONTAINER,
                resource_name="checkout",
                metric_name="cpu_utilization_percent",
                observed_value=92.0,
                expected_value=70.0,
                threshold_value=85.0,
                detection_method=DetectionMethod.THRESHOLD,
                severity=AnomalySeverity.HIGH,
                message="Container CPU utilization exceeded 85%.",
            ),
        ]

    return AnomalyDetectionReport(
        execution_status=execution_status,
        started_at=now,
        completed_at=now,
        duration_ms=10.0,
        metrics_snapshot=MetricsSnapshot(
            containers={
                "checkout": ContainerMetrics(
                    cpu_utilization_percent=92.0,
                    memory_usage_bytes=950_000_000,
                    memory_limit_bytes=1_000_000_000,
                )
            }
        ),
        anomalies=anomalies,
    )


@pytest.mark.asyncio
async def test_agent_2_output_generates_agent_3_runbooks():
    """Validate the real Diagnostician -> Runbook Generator integration."""

    # 1. Create real agents.
    diagnostician = DiagnosticianAgent()
    runbook_generator = RunbookGeneratorAgent()

    # 2. Prepare Agent 1 input.
    anomaly_report = build_anomaly_report()

    # 3. Execute Agent 2.
    diagnostic_report = await diagnostician.run(anomaly_report)

    assert diagnostic_report.agent_name == "diagnostician"
    assert diagnostic_report.diagnostic_status == "findings"
    assert diagnostic_report.execution_status == "success"

    hypothesis_codes = {
        hypothesis.code
        for hypothesis in diagnostic_report.hypotheses
    }

    assert hypothesis_codes == {
        "MEMORY_PRESSURE",
        "CPU_PRESSURE",
    }

    # 4. Pass the actual Agent 2 output to Agent 3.
    runbooks = await runbook_generator.run(diagnostic_report)

    # 5. Validate Agent 3 output.
    assert len(runbooks) == 2

    runbooks_by_code = {
        runbook.hypothesis.code: runbook
        for runbook in runbooks
    }

    for code in hypothesis_codes:
        runbook = runbooks_by_code[code]

        assert runbook.status == RunbookStatus.READY_FOR_REVIEW
        assert len(runbook.steps) == 3

        # Preserve the complete execution lineage.
        assert runbook.source_diagnostic_run_id == diagnostic_report.run_id
        assert runbook.source_detection_run_id == anomaly_report.run_id

        # Preserve anomaly references.
        for step in runbook.steps:
            assert (
                step.related_anomaly_ids
                == runbook.hypothesis.anomaly_ids
            )

        assert runbook.hypothesis.evidence

    assert runbooks_by_code["MEMORY_PRESSURE"].steps
    assert runbooks_by_code["CPU_PRESSURE"].steps


@pytest.mark.asyncio
async def test_no_anomalies_produces_no_runbooks():
    """No findings must not generate unnecessary runbooks."""

    diagnostician = DiagnosticianAgent()
    runbook_generator = RunbookGeneratorAgent()

    anomaly_report = build_anomaly_report(
        include_anomalies=False,
    )

    diagnostic_report = await diagnostician.run(anomaly_report)

    assert diagnostic_report.diagnostic_status == "no_anomalies"

    runbooks = await runbook_generator.run(diagnostic_report)

    assert runbooks == []


@pytest.mark.asyncio
async def test_degraded_diagnosis_produces_blocked_runbooks():
    """Runbooks from degraded diagnosis must require additional review."""

    diagnostician = DiagnosticianAgent()
    runbook_generator = RunbookGeneratorAgent()

    anomaly_report = build_anomaly_report(
        execution_status="degraded",
    )

    diagnostic_report = await diagnostician.run(anomaly_report)

    assert diagnostic_report.diagnostic_status == "findings"
    assert diagnostic_report.execution_status == "degraded"

    runbooks = await runbook_generator.run(diagnostic_report)

    assert len(runbooks) == 2

    for runbook in runbooks:
        assert runbook.status == RunbookStatus.BLOCKED
        assert runbook.blockers
        assert runbook.steps
