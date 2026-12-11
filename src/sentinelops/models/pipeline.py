from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sentinelops.models.agent import AnomalyDetectionReport
from sentinelops.models.diagnosis import DiagnosticReport
from sentinelops.models.executor_control import ExecutorControlReport
from sentinelops.models.runbook import RunbookReport


class PipelineStatus(StrEnum):
    """Overall status of one SentinelOps pipeline execution."""

    SUCCESS = "success"
    DEGRADED = "degraded"
    FAILED = "failed"


class PipelineStage(StrEnum):
    """Pipeline stage associated with an execution failure."""

    ANOMALY_DETECTION = "anomaly_detection"
    DIAGNOSIS = "diagnosis"
    RUNBOOK_GENERATION = "runbook_generation"
    EXECUTOR_CONTROL = "executor_control"


class PipelineReport(BaseModel):
    """Complete and traceable result of a SentinelOps workflow."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    run_id: UUID = Field(default_factory=uuid4)

    started_at: datetime
    completed_at: datetime
    duration_ms: float = Field(ge=0)

    status: PipelineStatus

    anomaly_report: AnomalyDetectionReport | None = None
    diagnostic_report: DiagnosticReport | None = None
    runbooks: list[RunbookReport] = Field(default_factory=list)
    executor_control_report: ExecutorControlReport | None = None

    failed_stage: PipelineStage | None = None
    error: str | None = None

    @model_validator(mode="after")
    def validate_pipeline_lineage(self) -> PipelineReport:
        """Ensure that every output belongs to the same execution chain."""

        if self.diagnostic_report is not None:
            if self.anomaly_report is None:
                raise ValueError(
                    "A diagnostic report requires an anomaly report."
                )

            if (
                self.diagnostic_report.source_run_id
                != self.anomaly_report.run_id
            ):
                raise ValueError(
                    "Diagnostic report references an incorrect detection run."
                )

        if self.runbooks:
            if self.diagnostic_report is None:
                raise ValueError(
                    "Runbooks require a diagnostic report."
                )

            for runbook in self.runbooks:
                if (
                    runbook.source_diagnostic_run_id
                    != self.diagnostic_report.run_id
                ):
                    raise ValueError(
                        "Runbook references an incorrect diagnostic run."
                    )

                if (
                    runbook.source_detection_run_id
                    != self.anomaly_report.run_id
                ):
                    raise ValueError(
                        "Runbook references an incorrect detection run."
                    )

        if self.executor_control_report is not None:
            if self.diagnostic_report is None or not self.runbooks:
                raise ValueError(
                    "Executor-Control results require diagnostic and runbook reports."
                )

            pipeline_runbook_ids = {
                runbook.runbook_id for runbook in self.runbooks
            }
            execution_runbook_ids = set(
                self.executor_control_report.execution_report.runbook_ids
            )

            if execution_runbook_ids != pipeline_runbook_ids:
                raise ValueError(
                    "Executor-Control references runbooks outside "
                    "or missing from this pipeline."
                )

        if self.status == PipelineStatus.FAILED:
            if self.failed_stage is None or not self.error:
                raise ValueError(
                    "Failed pipelines must include a failed stage and an error."
                )
        elif self.failed_stage is not None or self.error is not None:
            raise ValueError(
                "Successful or degraded pipelines cannot contain failure details."
            )

        return self
