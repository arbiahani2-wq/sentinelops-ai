"""Coordinate the SentinelOps multi-agent workflow."""

from collections.abc import Mapping
from datetime import UTC, datetime
from time import perf_counter
from typing import Protocol
from uuid import UUID

from sentinelops.models.agent import AnomalyDetectionReport
from sentinelops.models.diagnosis import DiagnosticReport
from sentinelops.models.execution import (
    ApprovalDecision,
    ExecutionMode,
    ExecutionStatus,
)
from sentinelops.models.executor_control import ExecutorControlReport
from sentinelops.models.pipeline import (
    PipelineReport,
    PipelineStage,
    PipelineStatus,
)
from sentinelops.models.runbook import RunbookReport, RunbookStatus
from sentinelops.models.verification import VerificationReportStatus


class AnomalyDetectorProtocol(Protocol):
    """Interface expected from Agent 1."""

    async def run(self) -> AnomalyDetectionReport:
        """Collect metrics and detect anomalies."""


class DiagnosticianProtocol(Protocol):
    """Interface expected from Agent 2."""

    async def run(
        self,
        anomaly_report: AnomalyDetectionReport,
    ) -> DiagnosticReport:
        """Analyze the detected anomalies."""


class RunbookGeneratorProtocol(Protocol):
    """Interface expected from Agent 3."""

    async def run(
        self,
        diagnostic_report: DiagnosticReport,
    ) -> list[RunbookReport]:
        """Generate runbooks from diagnostic hypotheses."""


class ExecutorControlProtocol(Protocol):
    """Interface expected from Agent 4."""

    async def run(
        self,
        runbooks: list[RunbookReport],
        *,
        mode: ExecutionMode,
        approvals: Mapping[
            tuple[UUID, str],
            ApprovalDecision,
        ] | None,
    ) -> ExecutorControlReport:
        """Execute runbooks and verify the resulting infrastructure state."""


class SentinelOpsOrchestrator:
    """Coordinate the complete SentinelOps workflow."""

    def __init__(
        self,
        anomaly_detector: AnomalyDetectorProtocol,
        diagnostician: DiagnosticianProtocol,
        runbook_generator: RunbookGeneratorProtocol,
        executor_control_agent: ExecutorControlProtocol | None = None,
    ) -> None:
        self._anomaly_detector = anomaly_detector
        self._diagnostician = diagnostician
        self._runbook_generator = runbook_generator
        self._executor_control_agent = executor_control_agent

    async def run(
        self,
        *,
        execution_mode: ExecutionMode = ExecutionMode.DRY_RUN,
        approvals: Mapping[
            tuple[UUID, str],
            ApprovalDecision,
        ] | None = None,
    ) -> PipelineReport:
        """Execute the configured agents sequentially."""

        started_at = datetime.now(UTC)
        timer_start = perf_counter()

        anomaly_report = None
        diagnostic_report = None
        runbooks: list[RunbookReport] = []
        executor_control_report = None

        # Stage 1: Anomaly detection.
        try:
            anomaly_report = await self._anomaly_detector.run()
        except Exception as exc:
            return self._build_failed_report(
                stage=PipelineStage.ANOMALY_DETECTION,
                error=exc,
                started_at=started_at,
                timer_start=timer_start,
            )

        # Stage 2: Incident diagnosis.
        try:
            diagnostic_report = await self._diagnostician.run(
                anomaly_report
            )
        except Exception as exc:
            return self._build_failed_report(
                stage=PipelineStage.DIAGNOSIS,
                error=exc,
                started_at=started_at,
                timer_start=timer_start,
                anomaly_report=anomaly_report,
            )

        # Stage 3: Runbook generation.
        try:
            runbooks = await self._runbook_generator.run(
                diagnostic_report
            )
        except Exception as exc:
            return self._build_failed_report(
                stage=PipelineStage.RUNBOOK_GENERATION,
                error=exc,
                started_at=started_at,
                timer_start=timer_start,
                anomaly_report=anomaly_report,
                diagnostic_report=diagnostic_report,
            )

        # Stage 4: Executor-Control (optional).
        # Do not call the execution engine when there are no runbooks.
        if self._executor_control_agent is not None and runbooks:
            try:
                executor_control_report = (
                    await self._executor_control_agent.run(
                        runbooks,
                        mode=execution_mode,
                        approvals=approvals,
                    )
                )
            except Exception as exc:
                return self._build_failed_report(
                    stage=PipelineStage.EXECUTOR_CONTROL,
                    error=exc,
                    started_at=started_at,
                    timer_start=timer_start,
                    anomaly_report=anomaly_report,
                    diagnostic_report=diagnostic_report,
                    runbooks=runbooks,
                )

        degraded = (
            anomaly_report.execution_status == "degraded"
            or diagnostic_report.execution_status == "degraded"
            or diagnostic_report.diagnostic_status == "inconclusive"
            or any(
                runbook.status == RunbookStatus.BLOCKED
                for runbook in runbooks
            )
        )

        if executor_control_report is not None:
            execution_status = (
                executor_control_report.execution_report.status
            )

            if execution_status not in {
                ExecutionStatus.DRY_RUN,
                ExecutionStatus.SUCCESS,
            }:
                degraded = True

            verification_report = (
                executor_control_report.verification_report
            )

            if (
                verification_report is not None
                and verification_report.overall_status
                != VerificationReportStatus.VERIFIED
            ):
                degraded = True

        status = (
            PipelineStatus.DEGRADED
            if degraded
            else PipelineStatus.SUCCESS
        )

        return self._build_report(
            status=status,
            started_at=started_at,
            timer_start=timer_start,
            anomaly_report=anomaly_report,
            diagnostic_report=diagnostic_report,
            runbooks=runbooks,
            executor_control_report=executor_control_report,
        )

    def _build_failed_report(
        self,
        stage: PipelineStage,
        error: Exception,
        started_at: datetime,
        timer_start: float,
        anomaly_report: AnomalyDetectionReport | None = None,
        diagnostic_report: DiagnosticReport | None = None,
        runbooks: list[RunbookReport] | None = None,
    ) -> PipelineReport:
        """Build a failed report while preserving completed outputs."""

        return self._build_report(
            status=PipelineStatus.FAILED,
            started_at=started_at,
            timer_start=timer_start,
            anomaly_report=anomaly_report,
            diagnostic_report=diagnostic_report,
            runbooks=runbooks,
            failed_stage=stage,
            error=f"{type(error).__name__}: {error}",
        )

    @staticmethod
    def _build_report(
        status: PipelineStatus,
        started_at: datetime,
        timer_start: float,
        anomaly_report: AnomalyDetectionReport | None = None,
        diagnostic_report: DiagnosticReport | None = None,
        runbooks: list[RunbookReport] | None = None,
        executor_control_report: ExecutorControlReport | None = None,
        failed_stage: PipelineStage | None = None,
        error: str | None = None,
    ) -> PipelineReport:
        """Create the final pipeline report."""

        completed_at = datetime.now(UTC)
        duration_ms = (perf_counter() - timer_start) * 1000

        return PipelineReport(
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            status=status,
            anomaly_report=anomaly_report,
            diagnostic_report=diagnostic_report,
            runbooks=runbooks or [],
            executor_control_report=executor_control_report,
            failed_stage=failed_stage,
            error=error,
        )
