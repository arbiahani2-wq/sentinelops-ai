
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sentinelops.models.diagnosis import IncidentHypothesis
from sentinelops.models.enrichment import RunbookEnrichment


class RunbookRiskLevel(StrEnum):
    """Operational risk associated with a runbook step."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RunbookStepType(StrEnum):
    """Type of operation proposed by the runbook."""

    OBSERVATION = "observation"
    VERIFICATION = "verification"
    REMEDIATION = "remediation"
    ROLLBACK = "rollback"
    POST_CHECK = "post_check"


class RunbookStatus(StrEnum):
    """Lifecycle status of a generated runbook."""

    DRAFT = "draft"
    BLOCKED = "blocked"
    READY_FOR_REVIEW = "ready_for_review"


class RunbookEnrichmentStatus(StrEnum):
    """Status of optional LLM enrichment."""

    NOT_REQUESTED = "not_requested"
    SUCCESS = "success"
    FALLBACK = "fallback"


class RunbookStep(BaseModel):
    """One structured and reviewable runbook instruction."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    step_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=3, max_length=120)

    step_type: RunbookStepType
    description: str = Field(min_length=1)

    instructions: list[str] = Field(min_length=1)
    preconditions: list[str] = Field(default_factory=list)
    expected_results: list[str] = Field(min_length=1)

    risk_level: RunbookRiskLevel = RunbookRiskLevel.LOW

    # Reference to a trusted action in the remediation catalog.
    # This is NOT an executable shell command.
    action_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[a-z0-9_.-]+$",
    )

    related_anomaly_ids: list[UUID] = Field(default_factory=list)

    requires_human_approval: bool = False

    @model_validator(mode="after")
    def enforce_safety_policy(self):
        dangerous_types = {
            RunbookStepType.REMEDIATION,
            RunbookStepType.ROLLBACK,
        }

        dangerous_risks = {
            RunbookRiskLevel.HIGH,
            RunbookRiskLevel.CRITICAL,
        }

        if (
            self.step_type in dangerous_types
            and not self.action_ref
        ):
            raise ValueError(
                "Remediation and rollback steps require "
                "a trusted action_ref."
            )

        if (
            self.step_type in dangerous_types
            or self.risk_level in dangerous_risks
        ):
            self.requires_human_approval = True

        return self


class RunbookReport(BaseModel):
    """Structured output generated from one diagnostic hypothesis."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    runbook_id: UUID = Field(default_factory=uuid4)

    agent_name: Literal["runbook_generator"] = "runbook_generator"

    # Links the runbook to Agent 2 and Agent 1.
    source_diagnostic_run_id: UUID
    source_detection_run_id: UUID

    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC)
    )

    # Preserve the original diagnostic hypothesis and its evidence.
    hypothesis: IncidentHypothesis

    status: RunbookStatus = RunbookStatus.DRAFT

    steps: list[RunbookStep] = Field(default_factory=list)

    overall_risk: RunbookRiskLevel = RunbookRiskLevel.LOW

    blockers: list[str] = Field(default_factory=list)

    human_approval_required: bool = False

    # Optional LLM enrichment metadata.
    enrichment_status: RunbookEnrichmentStatus = (
        RunbookEnrichmentStatus.NOT_REQUESTED
    )
    enrichment_attempts: int = Field(default=0, ge=0, le=3)
    enrichment: RunbookEnrichment | None = None
    enrichment_error: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_enrichment_metadata(self) -> Self:
        """Keep enrichment metadata consistent and bounded."""

        if self.enrichment_status == RunbookEnrichmentStatus.NOT_REQUESTED:
            if (
                self.enrichment_attempts != 0
                or self.enrichment is not None
                or self.enrichment_error is not None
            ):
                raise ValueError(
                    "Not-requested enrichment cannot contain attempts, "
                    "content or errors."
                )

        elif self.enrichment_status == RunbookEnrichmentStatus.SUCCESS:
            if not 1 <= self.enrichment_attempts <= 3:
                raise ValueError(
                    "Successful enrichment requires 1 to 3 attempts."
                )
            if self.enrichment is None:
                raise ValueError(
                    "Successful enrichment requires enrichment content."
                )
            if self.enrichment_error is not None:
                raise ValueError(
                    "Successful enrichment cannot contain an error."
                )

            valid_step_ids = {step.step_id for step in self.steps}
            unknown_step_ids = {
                item.step_id
                for item in self.enrichment.step_explanations
                if item.step_id not in valid_step_ids
            }
            if unknown_step_ids:
                raise ValueError(
                    "Enrichment references unknown runbook steps: "
                    f"{sorted(unknown_step_ids)}"
                )

        elif self.enrichment_status == RunbookEnrichmentStatus.FALLBACK:
            if not 1 <= self.enrichment_attempts <= 3:
                raise ValueError(
                    "Fallback requires 1 to 3 attempts."
                )
            if self.enrichment is not None:
                raise ValueError(
                    "Fallback must preserve the deterministic runbook."
                )
            if (
                self.enrichment_error is None
                or not self.enrichment_error.strip()
            ):
                raise ValueError(
                    "Fallback requires an explanatory error."
                )

        return self

    @model_validator(mode="after")
    def derive_report_safety(self):
        # Every step must have a unique identifier.
        step_ids = [step.step_id for step in self.steps]

        if len(step_ids) != len(set(step_ids)):
            raise ValueError(
                "Runbook step IDs must be unique."
            )

        # An empty runbook cannot be sent for review.
        if not self.steps:
            if "No safe runbook steps generated." not in self.blockers:
                self.blockers.append(
                    "No safe runbook steps generated."
                )

        # Calculate the maximum risk from all proposed steps.
        risk_order = {
            RunbookRiskLevel.LOW: 1,
            RunbookRiskLevel.MEDIUM: 2,
            RunbookRiskLevel.HIGH: 3,
            RunbookRiskLevel.CRITICAL: 4,
        }

        if self.steps:
            self.overall_risk = max(
                (step.risk_level for step in self.steps),
                key=risk_order.__getitem__,
            )

        # Approval is required if at least one step requires it.
        self.human_approval_required = (
            self.human_approval_required
            or any(step.requires_human_approval for step in self.steps)
        )

        # Derive report status.
        if self.blockers:
            self.status = RunbookStatus.BLOCKED
        elif self.steps:
            self.status = RunbookStatus.READY_FOR_REVIEW

        return self
