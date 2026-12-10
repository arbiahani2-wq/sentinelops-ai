
from datetime import UTC, datetime

import pytest

from sentinelops.agents.diagnostician import DiagnosticianAgent
from sentinelops.agents.runbook_generator import RunbookGeneratorAgent
from sentinelops.core.orchestrator import SentinelOpsOrchestrator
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
from sentinelops.models.pipeline import PipelineStage, PipelineStatus


def build_anomaly_report(
    include_anomalies: bool = True,
    execution_status: str = "success",
) -> AnomalyDetectionReport:
    """Create a synthetic but valid Agent 1 report."""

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
                message="Memory utilization exceeded 90%.",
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
                message="CPU utilization exceeded 85%.",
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


class StaticAnomalyDetector:
    """Test double providing a predefined Agent 1 report."""

    def __init__(self, report: AnomalyDetectionReport) -> None:
        self.report = report
        self.call_count = 0

    async def run(self) -> AnomalyDetectionReport:
        self.call_count += 1
        return self.report


class FailingAnomalyDetector:
    """Test double simulating an Agent 1 failure."""

    async def run(self) -> AnomalyDetectionReport:
        raise RuntimeError("Synthetic metrics collection failure.")


class FailingRunbookGenerator:
    """Test double simulating an Agent 3 failure."""

    def run(self, diagnostic_report):
        raise RuntimeError("Synthetic runbook generation failure.")


@pytest.mark.asyncio
async def test_orchestrator_executes_three_agents():
    anomaly_report = build_anomaly_report()

    detector = StaticAnomalyDetector(anomaly_report)

    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=detector,
        diagnostician=DiagnosticianAgent(),
        runbook_generator=RunbookGeneratorAgent(),
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.SUCCESS
    assert detector.call_count == 1

    assert result.anomaly_report is not None
    assert result.diagnostic_report is not None

    assert result.diagnostic_report.diagnostic_status == "findings"
    assert len(result.runbooks) == 2

    assert result.duration_ms >= 0

    # Verify execution lineage.
    for runbook in result.runbooks:
        assert (
            runbook.source_detection_run_id
            == result.anomaly_report.run_id
        )
        assert (
            runbook.source_diagnostic_run_id
            == result.diagnostic_report.run_id
        )


@pytest.mark.asyncio
async def test_orchestrator_handles_no_anomalies():
    detector = StaticAnomalyDetector(
        build_anomaly_report(include_anomalies=False)
    )

    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=detector,
        diagnostician=DiagnosticianAgent(),
        runbook_generator=RunbookGeneratorAgent(),
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.SUCCESS
    assert result.diagnostic_report is not None
    assert result.diagnostic_report.diagnostic_status == "no_anomalies"
    assert result.runbooks == []


@pytest.mark.asyncio
async def test_orchestrator_propagates_degraded_status():
    detector = StaticAnomalyDetector(
        build_anomaly_report(execution_status="degraded")
    )

    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=detector,
        diagnostician=DiagnosticianAgent(),
        runbook_generator=RunbookGeneratorAgent(),
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.DEGRADED
    assert result.diagnostic_report is not None
    assert len(result.runbooks) == 2

    for runbook in result.runbooks:
        assert runbook.status.value == "blocked"


@pytest.mark.asyncio
async def test_orchestrator_preserves_failure_stage():
    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=FailingAnomalyDetector(),
        diagnostician=DiagnosticianAgent(),
        runbook_generator=RunbookGeneratorAgent(),
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.FAILED
    assert result.failed_stage == PipelineStage.ANOMALY_DETECTION
    assert "Synthetic metrics collection failure" in result.error
    assert result.anomaly_report is None
    assert result.diagnostic_report is None


@pytest.mark.asyncio
async def test_orchestrator_preserves_partial_results_on_agent_3_failure():
    anomaly_report = build_anomaly_report()
    detector = StaticAnomalyDetector(anomaly_report)

    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=detector,
        diagnostician=DiagnosticianAgent(),
        runbook_generator=FailingRunbookGenerator(),
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.FAILED
    assert result.failed_stage == PipelineStage.RUNBOOK_GENERATION

    # Results from the completed agents must remain available.
    assert result.anomaly_report is not None
    assert result.diagnostic_report is not None
    assert result.runbooks == []
    assert result.error is not None
