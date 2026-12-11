"""Aggregated report produced by Executor-Control."""

from pydantic import BaseModel, ConfigDict, model_validator

from sentinelops.models.execution import ExecutionReport
from sentinelops.models.verification import PostExecutionVerificationReport


class ExecutorControlReport(BaseModel):
    """Complete execution and post-execution verification output."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    execution_report: ExecutionReport
    verification_report: PostExecutionVerificationReport | None = None

    @model_validator(mode="after")
    def validate_execution_lineage(self):
        """Ensure both reports belong to the same execution."""

        if self.verification_report is not None:
            if (
                self.verification_report.execution_id
                != self.execution_report.execution_id
            ):
                raise ValueError(
                    "Verification report references a different execution."
                )

        return self
