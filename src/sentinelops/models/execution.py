"""Execution and human-approval models for Executor-Control."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ExecutionMode(StrEnum):
    """Execution environment."""

    DRY_RUN = "dry_run"
    LIVE = "live"


class ApprovalOutcome(StrEnum):
    """Human approval decision."""

    APPROVED = "approved"
    REJECTED = "rejected"


class StepExecutionStatus(StrEnum):
    """Status of an individual runbook step execution."""

    BLOCKED = "blocked"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVAL_REJECTED = "approval_rejected"
    DRY_RUN = "dry_run"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class ExecutionStatus(StrEnum):
    """Overall status of an execution request."""

    BLOCKED = "blocked"
    AWAITING_APPROVAL = "awaiting_approval"
    DRY_RUN = "dry_run"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class ApprovalDecision(BaseModel):
    """Immutable human decision bound to one exact execution intent."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        frozen=True,
    )

    approval_id: UUID = Field(default_factory=uuid4)
    execution_id: UUID
    runbook_id: UUID
    step_id: str = Field(min_length=1, max_length=64)
    action_ref: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[a-z0-9_.-]+$",
    )
    intent_fingerprint: str = Field(
        pattern=r"^[a-f0-9]{64}$",
    )

    outcome: ApprovalOutcome
    decided_by: str = Field(min_length=1, max_length=128)
    decided_at: datetime
    reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_decision(self):
        """Reject incomplete or malformed approval records."""

        if not self.decided_by.strip():
            raise ValueError("Approver identity cannot be empty.")

        if (
            self.decided_at.tzinfo is None
            or self.decided_at.utcoffset() is None
        ):
            raise ValueError("Approval timestamp must include a timezone.")

        return self


class StepExecutionResult(BaseModel):
    """Execution result for one runbook step."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    runbook_id: UUID
    step_id: str = Field(min_length=1, max_length=64)

    action_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[a-z0-9_.-]+$",
    )
    intent_fingerprint: str | None = Field(
        default=None,
        pattern=r"^[a-f0-9]{64}$",
    )

    status: StepExecutionStatus
    approval_required: bool = False
    approval_decision: ApprovalDecision | None = None

    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: float | None = Field(default=None, ge=0)

    output_summary: str | None = Field(default=None, max_length=2000)
    error: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_execution_result(self):
        """Enforce action, approval and timing consistency."""

        if (self.action_ref is None) != (
            self.intent_fingerprint is None
        ):
            raise ValueError(
                "Action reference and intent fingerprint must be provided together."
            )

        action_required_statuses = {
            StepExecutionStatus.AWAITING_APPROVAL,
            StepExecutionStatus.APPROVAL_REJECTED,
            StepExecutionStatus.DRY_RUN,
            StepExecutionStatus.SUCCEEDED,
        }

        if (
            self.status in action_required_statuses
            and self.action_ref is None
        ):
            raise ValueError(
                "This execution status requires a registered action reference."
            )

        if self.status == StepExecutionStatus.AWAITING_APPROVAL:
            if not self.approval_required:
                raise ValueError(
                    "An approval request requires approval_required=True."
                )
            if self.approval_decision is not None:
                raise ValueError(
                    "A pending approval cannot already contain a decision."
                )

        if self.status == StepExecutionStatus.APPROVAL_REJECTED:
            if (
                self.approval_decision is None
                or self.approval_decision.outcome
                != ApprovalOutcome.REJECTED
            ):
                raise ValueError(
                    "Rejected execution requires a rejected approval decision."
                )

        if (
            self.status == StepExecutionStatus.SUCCEEDED
            and self.approval_required
        ):
            if (
                self.approval_decision is None
                or self.approval_decision.outcome
                != ApprovalOutcome.APPROVED
            ):
                raise ValueError(
                    "Successful execution requires explicit human approval."
                )

        decision = self.approval_decision

        if decision is not None:
            if (
                decision.runbook_id != self.runbook_id
                or decision.step_id != self.step_id
                or decision.action_ref != self.action_ref
                or decision.intent_fingerprint != self.intent_fingerprint
            ):
                raise ValueError(
                    "Approval decision does not match the execution intent."
                )

            if (
                decision.outcome == ApprovalOutcome.REJECTED
                and self.status != StepExecutionStatus.APPROVAL_REJECTED
            ):
                raise ValueError(
                    "A rejected approval cannot authorize another execution status."
                )

        has_start = self.started_at is not None
        has_completion = self.completed_at is not None

        if has_start != has_completion:
            raise ValueError(
                "Start and completion timestamps must be provided together."
            )

        if self.duration_ms is not None and not has_start:
            raise ValueError(
                "Execution duration requires start and completion timestamps."
            )

        if has_start and self.completed_at < self.started_at:
            raise ValueError(
                "Completion timestamp cannot precede start timestamp."
            )

        if (
            self.status == StepExecutionStatus.FAILED
            and not self.error
        ):
            raise ValueError("Failed execution requires an error description.")

        return self


class ExecutionReport(BaseModel):
    """Complete report for one Executor-Control request."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    execution_id: UUID = Field(default_factory=uuid4)

    mode: ExecutionMode
    status: ExecutionStatus

    runbook_ids: list[UUID] = Field(min_length=1)
    step_results: list[StepExecutionResult] = Field(default_factory=list)

    started_at: datetime
    completed_at: datetime
    duration_ms: float = Field(ge=0)

    error: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_execution_report(self):
        """Validate execution lineage and mode consistency."""

        if self.completed_at < self.started_at:
            raise ValueError(
                "Execution completion cannot precede execution start."
            )

        if len(self.runbook_ids) != len(set(self.runbook_ids)):
            raise ValueError("Execution report contains duplicate runbook IDs.")

        seen_steps: set[tuple[UUID, str]] = set()

        for result in self.step_results:
            if result.runbook_id not in self.runbook_ids:
                raise ValueError(
                    "Step result references a runbook outside this execution."
                )

            step_key = (result.runbook_id, result.step_id)

            if step_key in seen_steps:
                raise ValueError(
                    "Execution report contains duplicate step results."
                )

            seen_steps.add(step_key)

            decision = result.approval_decision

            if (
                decision is not None
                and decision.execution_id != self.execution_id
            ):
                raise ValueError(
                    "Approval decision references a different execution."
                )

            if (
                self.mode == ExecutionMode.LIVE
                and result.status == StepExecutionStatus.DRY_RUN
            ):
                raise ValueError(
                    "Live execution cannot contain dry-run step results."
                )

        if (
            self.status == ExecutionStatus.DRY_RUN
            and self.mode != ExecutionMode.DRY_RUN
        ):
            raise ValueError(
                "Dry-run report status requires dry-run execution mode."
            )

        if (
            self.status == ExecutionStatus.FAILED
            and not self.error
        ):
            raise ValueError("Failed execution report requires an error.")

        return self
