"""Post-execution verification models."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    model_validator,
)

from sentinelops.models.health import HealthStatus


class VerificationStatus(StrEnum):
    """Result of verifying one executed runbook step."""

    VERIFIED = "verified"
    NOT_VERIFIED = "not_verified"
    UNKNOWN = "unknown"
    SKIPPED = "skipped"


class VerificationReportStatus(StrEnum):
    """Aggregated status of a post-execution verification."""

    VERIFIED = "verified"
    NOT_VERIFIED = "not_verified"
    UNKNOWN = "unknown"
    PARTIAL = "partial"
    SKIPPED = "skipped"


class ComponentVerificationResult(BaseModel):
    """Observed health of one resource after an operation."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    resource_key: str = Field(min_length=1, max_length=256)
    observed_status: HealthStatus | None = None
    message: str | None = Field(default=None, max_length=1000)
    observed_at: datetime | None = None


class StepVerificationResult(BaseModel):
    """Post-execution verification for one runbook step."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    execution_id: UUID
    runbook_id: UUID
    step_id: str = Field(min_length=1, max_length=64)
    action_ref: str | None = Field(default=None, max_length=128)

    status: VerificationStatus
    component_checks: list[ComponentVerificationResult] = Field(
        default_factory=list
    )

    verified_at: datetime
    summary: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_verification_evidence(self):
        """Ensure verification status is supported by observed evidence."""

        resource_keys = [
            check.resource_key for check in self.component_checks
        ]

        if len(resource_keys) != len(set(resource_keys)):
            raise ValueError(
                "Component verification resource keys must be unique."
            )

        if self.status == VerificationStatus.VERIFIED:
            if not self.component_checks:
                raise ValueError(
                    "Verified status requires component health evidence."
                )

            if any(
                check.observed_status != HealthStatus.HEALTHY
                for check in self.component_checks
            ):
                raise ValueError(
                    "Verified status requires every targeted component "
                    "to be healthy."
                )

        elif self.status == VerificationStatus.NOT_VERIFIED:
            if not any(
                check.observed_status
                in {HealthStatus.UNHEALTHY, HealthStatus.DEGRADED}
                for check in self.component_checks
            ):
                raise ValueError(
                    "Not-verified status requires degraded or unhealthy evidence."
                )

        return self


class PostExecutionVerificationReport(BaseModel):
    """Traceable verification report for one execution request."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    verification_id: UUID = Field(default_factory=uuid4)
    execution_id: UUID

    step_results: list[StepVerificationResult] = Field(default_factory=list)

    started_at: datetime
    completed_at: datetime
    duration_ms: float = Field(ge=0)

    error: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_report_lineage(self):
        """Validate verification lineage and result uniqueness."""

        if self.completed_at < self.started_at:
            raise ValueError(
                "Verification completion cannot precede its start."
            )

        seen_steps: set[tuple[UUID, str]] = set()

        for result in self.step_results:
            if result.execution_id != self.execution_id:
                raise ValueError(
                    "Verification result references a different execution."
                )

            step_key = (result.runbook_id, result.step_id)

            if step_key in seen_steps:
                raise ValueError(
                    "Verification report contains duplicate step results."
                )

            seen_steps.add(step_key)

        return self

    @computed_field
    @property
    def overall_status(self) -> VerificationReportStatus:
        """Aggregate individual verification results."""

        statuses = {
            result.status
            for result in self.step_results
            if result.status != VerificationStatus.SKIPPED
        }

        if not statuses:
            return VerificationReportStatus.SKIPPED

        if len(statuses) > 1:
            return VerificationReportStatus.PARTIAL

        status = next(iter(statuses))

        return VerificationReportStatus(status.value)
