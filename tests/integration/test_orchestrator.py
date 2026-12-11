
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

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
from sentinelops.models.execution import (
    ExecutionMode,
    ExecutionReport,
    ExecutionStatus,
)
from sentinelops.models.executor_control import ExecutorControlReport
from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
)
from sentinelops.models.pipeline import (
    PipelineReport,
    PipelineStage,
    PipelineStatus,
)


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


async def build_pipeline_with_runbooks():
    """Build a valid pipeline containing generated runbooks."""

    detector = StaticAnomalyDetector(build_anomaly_report())

    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=detector,
        diagnostician=DiagnosticianAgent(),
        runbook_generator=RunbookGeneratorAgent(),
    )

    pipeline = await orchestrator.run()

    assert pipeline.runbooks
    return pipeline


def attach_executor_control_report(pipeline, runbook_ids):
    """Attach a valid execution report to an existing pipeline."""

    now = datetime.now(UTC)

    execution = ExecutionReport(
        mode=ExecutionMode.DRY_RUN,
        status=ExecutionStatus.DRY_RUN,
        runbook_ids=runbook_ids,
        started_at=now,
        completed_at=now,
        duration_ms=10.0,
    )

    control_report = ExecutorControlReport(
        execution_report=execution,
    )

    payload = pipeline.model_dump(mode="python", exclude_computed_fields=True)
    payload["executor_control_report"] = control_report

    return PipelineReport.model_validate(payload)


@pytest.mark.asyncio
async def test_pipeline_accepts_matching_executor_control_report():
    pipeline = await build_pipeline_with_runbooks()

    runbook_ids = [
        runbook.runbook_id
        for runbook in pipeline.runbooks
    ]

    result = attach_executor_control_report(
        pipeline,
        runbook_ids,
    )

    assert result.executor_control_report is not None

    assert set(
        result.executor_control_report.execution_report.runbook_ids
    ) == set(runbook_ids)


@pytest.mark.asyncio
async def test_pipeline_rejects_foreign_runbook_reference():
    pipeline = await build_pipeline_with_runbooks()

    with pytest.raises(
        ValidationError,
        match="runbooks outside",
    ):
        attach_executor_control_report(
            pipeline,
            [uuid4()],
        )


@pytest.mark.asyncio
async def test_pipeline_rejects_incomplete_runbook_references():
    pipeline = await build_pipeline_with_runbooks()

    incomplete_ids = [
        pipeline.runbooks[0].runbook_id,
    ]

    with pytest.raises(
        ValidationError,
        match="runbooks outside",
    ):
        attach_executor_control_report(
            pipeline,
            incomplete_ids,
        )


class RecordingExecutorControlAgent:
    """Test double recording Agent 4 calls."""

    def __init__(self, error=None):
        self.error = error
        self.calls = []

    async def run(self, runbooks, *, mode, approvals):
        self.calls.append(
            {
                "runbooks": runbooks,
                "mode": mode,
                "approvals": approvals,
            }
        )

        if self.error is not None:
            raise self.error

        now = datetime.now(UTC)

        execution = ExecutionReport(
            mode=mode,
            status=(
                ExecutionStatus.DRY_RUN
                if mode == ExecutionMode.DRY_RUN
                else ExecutionStatus.SUCCESS
            ),
            runbook_ids=[
                runbook.runbook_id for runbook in runbooks
            ],
            started_at=now,
            completed_at=now,
            duration_ms=10.0,
        )

        return ExecutorControlReport(
            execution_report=execution,
        )


@pytest.mark.asyncio
async def test_orchestrator_executes_agent_4_in_dry_run():
    detector = StaticAnomalyDetector(build_anomaly_report())
    executor_control = RecordingExecutorControlAgent()

    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=detector,
        diagnostician=DiagnosticianAgent(),
        runbook_generator=RunbookGeneratorAgent(),
        executor_control_agent=executor_control,
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.SUCCESS
    assert result.executor_control_report is not None

    assert len(executor_control.calls) == 1
    assert (
        executor_control.calls[0]["mode"]
        == ExecutionMode.DRY_RUN
    )
    assert executor_control.calls[0]["approvals"] is None

    assert set(
        result.executor_control_report.execution_report.runbook_ids
    ) == {runbook.runbook_id for runbook in result.runbooks}


@pytest.mark.asyncio
async def test_orchestrator_skips_agent_4_when_no_runbooks():
    detector = StaticAnomalyDetector(
        build_anomaly_report(include_anomalies=False)
    )
    executor_control = RecordingExecutorControlAgent()

    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=detector,
        diagnostician=DiagnosticianAgent(),
        runbook_generator=RunbookGeneratorAgent(),
        executor_control_agent=executor_control,
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.SUCCESS
    assert result.runbooks == []
    assert result.executor_control_report is None
    assert executor_control.calls == []


@pytest.mark.asyncio
async def test_orchestrator_preserves_results_on_agent_4_failure():
    anomaly_report = build_anomaly_report()
    detector = StaticAnomalyDetector(anomaly_report)

    executor_control = RecordingExecutorControlAgent(
        error=RuntimeError("Synthetic Agent 4 failure.")
    )

    orchestrator = SentinelOpsOrchestrator(
        anomaly_detector=detector,
        diagnostician=DiagnosticianAgent(),
        runbook_generator=RunbookGeneratorAgent(),
        executor_control_agent=executor_control,
    )

    result = await orchestrator.run()

    assert result.status == PipelineStatus.FAILED
    assert result.failed_stage == PipelineStage.EXECUTOR_CONTROL
    assert "Synthetic Agent 4 failure" in result.error

    assert result.anomaly_report is not None
    assert result.diagnostic_report is not None
    assert result.runbooks
    assert result.executor_control_report is None

    assert len(executor_control.calls) == 1
