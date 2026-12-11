"""Controlled execution engine with dry-run and approval-gated live modes."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID, uuid4

from sentinelops.models.execution import (
    ApprovalDecision,
    ExecutionMode,
    ExecutionReport,
    ExecutionStatus,
    StepExecutionResult,
    StepExecutionStatus,
)
from sentinelops.models.runbook import (
    RunbookReport,
    RunbookStatus,
    RunbookStep,
    RunbookStepType,
)
from sentinelops.remediation.action_registry import ActionRegistry
from sentinelops.remediation.approval_gate import (
    ApprovalGate,
    ApprovalGateError,
    ApprovalRejectedError,
    ApprovalRequiredError,
)
from sentinelops.remediation.executor_registry import (
    ExecutionRequest,
    ExecutorOutcome,
    ExecutorRegistry,
)

_EXECUTABLE_STEP_TYPES = {
    RunbookStepType.REMEDIATION,
    RunbookStepType.ROLLBACK,
}


class ExecutionEngineError(RuntimeError):
    """Raised when an execution request cannot be processed."""


class ExecutionEngine:
    """Validate and execute runbook actions under explicit safety controls."""

    def __init__(
        self,
        action_registry: ActionRegistry,
        executor_registry: ExecutorRegistry,
        approval_gate: ApprovalGate | None = None,
    ) -> None:
        self._action_registry = action_registry
        self._executor_registry = executor_registry
        self._approval_gate = approval_gate

    async def execute(
        self,
        runbooks: Sequence[RunbookReport],
        *,
        mode: ExecutionMode = ExecutionMode.DRY_RUN,
        execution_id: UUID | None = None,
        approvals: Mapping[
            tuple[UUID, str], ApprovalDecision
        ] | None = None,
    ) -> ExecutionReport:
        """Execute or simulate eligible runbook actions."""

        if not runbooks:
            raise ExecutionEngineError(
                "At least one runbook is required."
            )

        if mode == ExecutionMode.LIVE and self._approval_gate is None:
            raise ExecutionEngineError(
                "Live mode requires a configured ApprovalGate."
            )

        current_execution_id = execution_id or uuid4()
        approval_decisions = approvals or {}

        started_at = datetime.now(UTC)
        timer_start = perf_counter()

        results: list[StepExecutionResult] = []
        blocked_runbooks = 0

        for runbook in runbooks:
            runbook_is_blocked = (
                runbook.status != RunbookStatus.READY_FOR_REVIEW
                or bool(runbook.blockers)
            )

            if runbook_is_blocked:
                blocked_runbooks += 1

            for step in runbook.steps:
                if step.step_type not in _EXECUTABLE_STEP_TYPES:
                    results.append(
                        StepExecutionResult(
                            runbook_id=runbook.runbook_id,
                            step_id=step.step_id,
                            status=StepExecutionStatus.SKIPPED,
                            output_summary=(
                                "Non-remediation step: no action was executed."
                            ),
                        )
                    )
                    continue

                fingerprint = self._fingerprint(runbook, step)

                if runbook_is_blocked:
                    reason = (
                        "; ".join(runbook.blockers)
                        or f"Runbook status is {runbook.status.value}."
                    )
                    results.append(
                        self._blocked_result(
                            runbook,
                            step,
                            fingerprint,
                            reason,
                        )
                    )
                    continue

                try:
                    self._action_registry.validate_step(step)
                except ValueError as exc:
                    results.append(
                        self._blocked_result(
                            runbook,
                            step,
                            fingerprint,
                            str(exc),
                        )
                    )
                    continue

                executor = self._executor_registry.resolve(step.action_ref)

                if executor is None:
                    results.append(
                        self._blocked_result(
                            runbook,
                            step,
                            fingerprint,
                            (
                                "No executor is registered for trusted action "
                                f"'{step.action_ref}'."
                            ),
                        )
                    )
                    continue

                request = ExecutionRequest(
                    execution_id=current_execution_id,
                    runbook_id=runbook.runbook_id,
                    step_id=step.step_id,
                    action_ref=step.action_ref,
                    intent_fingerprint=fingerprint,
                )

                if mode == ExecutionMode.DRY_RUN:
                    results.append(
                        StepExecutionResult(
                            runbook_id=runbook.runbook_id,
                            step_id=step.step_id,
                            action_ref=step.action_ref,
                            intent_fingerprint=fingerprint,
                            status=StepExecutionStatus.DRY_RUN,
                            approval_required=step.requires_human_approval,
                            output_summary=(
                                f"Dry-run only: action '{step.action_ref}' "
                                "is available. No operation was executed."
                            ),
                        )
                    )
                    continue

                decision = approval_decisions.get(
                    (runbook.runbook_id, step.step_id)
                )

                try:
                    approved_decision = self._approval_gate.authorize(
                        request,
                        decision,
                        approval_required=step.requires_human_approval,
                    )

                except ApprovalRequiredError as exc:
                    results.append(
                        StepExecutionResult(
                            runbook_id=runbook.runbook_id,
                            step_id=step.step_id,
                            action_ref=step.action_ref,
                            intent_fingerprint=fingerprint,
                            status=StepExecutionStatus.AWAITING_APPROVAL,
                            approval_required=True,
                            error=str(exc),
                        )
                    )
                    continue

                except ApprovalRejectedError as exc:
                    results.append(
                        StepExecutionResult(
                            runbook_id=runbook.runbook_id,
                            step_id=step.step_id,
                            action_ref=step.action_ref,
                            intent_fingerprint=fingerprint,
                            status=StepExecutionStatus.APPROVAL_REJECTED,
                            approval_required=True,
                            approval_decision=decision,
                            error=str(exc),
                        )
                    )
                    continue

                except ApprovalGateError as exc:
                    results.append(
                        self._blocked_result(
                            runbook,
                            step,
                            fingerprint,
                            str(exc),
                        )
                    )
                    continue

                action_started_at = datetime.now(UTC)
                action_timer_start = perf_counter()

                try:
                    outcome = await executor.execute(request)

                    if not isinstance(outcome, ExecutorOutcome):
                        raise TypeError(
                            "Executor must return an ExecutorOutcome."
                        )

                    action_completed_at = datetime.now(UTC)
                    action_duration_ms = (
                        perf_counter() - action_timer_start
                    ) * 1000

                    if outcome.succeeded:
                        results.append(
                            StepExecutionResult(
                                runbook_id=runbook.runbook_id,
                                step_id=step.step_id,
                                action_ref=step.action_ref,
                                intent_fingerprint=fingerprint,
                                status=StepExecutionStatus.SUCCEEDED,
                                approval_required=step.requires_human_approval,
                                approval_decision=approved_decision,
                                started_at=action_started_at,
                                completed_at=action_completed_at,
                                duration_ms=action_duration_ms,
                                output_summary=outcome.output_summary,
                            )
                        )
                    else:
                        results.append(
                            StepExecutionResult(
                                runbook_id=runbook.runbook_id,
                                step_id=step.step_id,
                                action_ref=step.action_ref,
                                intent_fingerprint=fingerprint,
                                status=StepExecutionStatus.FAILED,
                                approval_required=step.requires_human_approval,
                                approval_decision=approved_decision,
                                started_at=action_started_at,
                                completed_at=action_completed_at,
                                duration_ms=action_duration_ms,
                                error=outcome.error,
                                output_summary=outcome.output_summary,
                            )
                        )

                except Exception as exc:
                    action_completed_at = datetime.now(UTC)
                    action_duration_ms = (
                        perf_counter() - action_timer_start
                    ) * 1000

                    results.append(
                        StepExecutionResult(
                            runbook_id=runbook.runbook_id,
                            step_id=step.step_id,
                            action_ref=step.action_ref,
                            intent_fingerprint=fingerprint,
                            status=StepExecutionStatus.FAILED,
                            approval_required=step.requires_human_approval,
                            approval_decision=approved_decision,
                            started_at=action_started_at,
                            completed_at=action_completed_at,
                            duration_ms=action_duration_ms,
                            error=f"{type(exc).__name__}: {exc}"[:2000],
                        )
                    )

        statuses = {result.status for result in results}

        if mode == ExecutionMode.DRY_RUN:
            has_blocked = (
                blocked_runbooks > 0
                or StepExecutionStatus.BLOCKED in statuses
            )
            has_dry_run = StepExecutionStatus.DRY_RUN in statuses

            if has_blocked and has_dry_run:
                overall_status = ExecutionStatus.PARTIAL
            elif has_blocked:
                overall_status = ExecutionStatus.BLOCKED
            else:
                overall_status = ExecutionStatus.DRY_RUN

        else:
            has_success = StepExecutionStatus.SUCCEEDED in statuses
            has_failure = StepExecutionStatus.FAILED in statuses
            has_pending = StepExecutionStatus.AWAITING_APPROVAL in statuses
            has_rejection = StepExecutionStatus.APPROVAL_REJECTED in statuses
            has_blocked = (
                blocked_runbooks > 0
                or StepExecutionStatus.BLOCKED in statuses
            )

            if has_success and (
                has_failure or has_pending or has_rejection or has_blocked
            ):
                overall_status = ExecutionStatus.PARTIAL
            elif has_failure:
                overall_status = ExecutionStatus.FAILED
            elif has_pending:
                overall_status = ExecutionStatus.AWAITING_APPROVAL
            elif has_rejection or has_blocked:
                overall_status = ExecutionStatus.BLOCKED
            else:
                overall_status = ExecutionStatus.SUCCESS

        completed_at = datetime.now(UTC)
        duration_ms = (perf_counter() - timer_start) * 1000

        return ExecutionReport(
            execution_id=current_execution_id,
            mode=mode,
            status=overall_status,
            runbook_ids=[runbook.runbook_id for runbook in runbooks],
            step_results=results,
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            error=(
                "All attempted actions failed."
                if overall_status == ExecutionStatus.FAILED
                else None
            ),
        )

    @staticmethod
    def _fingerprint(
        runbook: RunbookReport,
        step: RunbookStep,
    ) -> str:
        """Create a deterministic fingerprint of the exact action intent."""

        payload = {
            "schema_version": 1,
            "runbook_id": str(runbook.runbook_id),
            "hypothesis_code": runbook.hypothesis.code,
            "affected_resources": runbook.hypothesis.affected_resources,
            "step": step.model_dump(mode="json"),
        }

        canonical_payload = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

        return hashlib.sha256(
            canonical_payload.encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _blocked_result(
        runbook: RunbookReport,
        step: RunbookStep,
        fingerprint: str,
        reason: str,
    ) -> StepExecutionResult:
        """Build a blocked result without invoking an executor."""

        return StepExecutionResult(
            runbook_id=runbook.runbook_id,
            step_id=step.step_id,
            action_ref=step.action_ref,
            intent_fingerprint=fingerprint,
            status=StepExecutionStatus.BLOCKED,
            approval_required=step.requires_human_approval,
            error=reason[:2000],
        )
