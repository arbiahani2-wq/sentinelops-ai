"""Verify infrastructure health after controlled remediation."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from time import perf_counter
from typing import Protocol

from sentinelops.models.execution import (
    ExecutionMode,
    ExecutionReport,
    StepExecutionStatus,
)
from sentinelops.models.health import HealthSnapshot, HealthStatus
from sentinelops.models.runbook import RunbookReport
from sentinelops.models.verification import (
    ComponentVerificationResult,
    PostExecutionVerificationReport,
    StepVerificationResult,
    VerificationStatus,
)


class HealthSnapshotProvider(Protocol):
    """Interface expected from an infrastructure health provider."""

    async def collect(self) -> HealthSnapshot:
        """Collect a current infrastructure health snapshot."""


class PostExecutionVerifierError(RuntimeError):
    """Raised when post-execution verification cannot be initialized."""


class PostExecutionVerifier:
    """Verify remediation outcomes using independent health observations."""

    def __init__(
        self,
        health_provider: HealthSnapshotProvider,
        *,
        max_snapshot_age_seconds: int = 120,
        clock=None,
    ) -> None:
        if (
            not isinstance(max_snapshot_age_seconds, int)
            or isinstance(max_snapshot_age_seconds, bool)
            or max_snapshot_age_seconds <= 0
        ):
            raise ValueError(
                "max_snapshot_age_seconds must be a positive integer."
            )

        self._health_provider = health_provider
        self._max_snapshot_age = timedelta(
            seconds=max_snapshot_age_seconds
        )
        self._clock = clock or (lambda: datetime.now(UTC))

    async def verify(
        self,
        execution_report: ExecutionReport,
        runbooks: Sequence[RunbookReport],
    ) -> PostExecutionVerificationReport:
        """Verify successful live actions against current component health."""

        started_at = self._clock()
        if started_at.tzinfo is None or started_at.utcoffset() is None:
            raise PostExecutionVerifierError(
                "Verifier clock must return a timezone-aware datetime."
            )

        timer_start = perf_counter()

        runbook_map = {
            runbook.runbook_id: runbook
            for runbook in runbooks
        }

        successful_results = [
            result
            for result in execution_report.step_results
            if result.status == StepExecutionStatus.SUCCEEDED
        ]

        snapshot = None
        collection_error = None

        # Collect health only when a real LIVE action succeeded.
        if (
            execution_report.mode == ExecutionMode.LIVE
            and successful_results
        ):
            try:
                snapshot = await self._health_provider.collect()
            except Exception as exc:
                collection_error = (
                    f"{type(exc).__name__}: {exc}"
                )[:2000]

        verification_results: list[StepVerificationResult] = []

        for execution_result in execution_report.step_results:
            runbook = runbook_map.get(execution_result.runbook_id)

            if execution_result.status != StepExecutionStatus.SUCCEEDED:
                verification_results.append(
                    self._skipped_result(
                        execution_report.execution_id,
                        execution_result,
                        "Action was not successfully executed.",
                    )
                )
                continue

            if execution_report.mode != ExecutionMode.LIVE:
                verification_results.append(
                    self._skipped_result(
                        execution_report.execution_id,
                        execution_result,
                        "Dry-run cannot prove that infrastructure changed.",
                    )
                )
                continue

            if runbook is None:
                verification_results.append(
                    self._unknown_result(
                        execution_report.execution_id,
                        execution_result,
                        [],
                        "Source runbook is missing.",
                    )
                )
                continue

            resources = runbook.hypothesis.affected_resources

            if not resources:
                verification_results.append(
                    self._unknown_result(
                        execution_report.execution_id,
                        execution_result,
                        [],
                        "No affected resources were identified.",
                    )
                )
                continue

            if collection_error is not None:
                checks = [
                    ComponentVerificationResult(
                        resource_key=resource,
                        observed_status=HealthStatus.UNKNOWN,
                        message="Health collection failed.",
                    )
                    for resource in resources
                ]

                verification_results.append(
                    self._unknown_result(
                        execution_report.execution_id,
                        execution_result,
                        checks,
                        f"Health collection failed: {collection_error}",
                    )
                )
                continue

            if snapshot is None:
                verification_results.append(
                    self._unknown_result(
                        execution_report.execution_id,
                        execution_result,
                        [],
                        "No health snapshot is available.",
                    )
                )
                continue

            if not self._is_fresh(snapshot.collected_at, started_at):
                checks = [
                    ComponentVerificationResult(
                        resource_key=resource,
                        observed_status=HealthStatus.UNKNOWN,
                        message="Health snapshot is stale or has an invalid timestamp.",
                        observed_at=snapshot.collected_at,
                    )
                    for resource in resources
                ]

                verification_results.append(
                    self._unknown_result(
                        execution_report.execution_id,
                        execution_result,
                        checks,
                        "Health snapshot is stale or has an invalid timestamp.",
                    )
                )
                continue

            component_checks: list[ComponentVerificationResult] = []

            for resource in resources:
                check = snapshot.components.get(resource)

                if check is None:
                    component_checks.append(
                        ComponentVerificationResult(
                            resource_key=resource,
                            observed_status=None,
                            message="Resource was not found in the health snapshot.",
                        )
                    )
                    continue

                if not self._is_fresh(check.checked_at, started_at):
                    component_checks.append(
                        ComponentVerificationResult(
                            resource_key=resource,
                            observed_status=HealthStatus.UNKNOWN,
                            message="Component health observation is stale.",
                            observed_at=check.checked_at,
                        )
                    )
                    continue

                component_checks.append(
                    ComponentVerificationResult(
                        resource_key=resource,
                        observed_status=check.status,
                        message=check.message,
                        observed_at=check.checked_at,
                    )
                )

            observed_statuses = [
                check.observed_status
                for check in component_checks
            ]

            if all(
                status == HealthStatus.HEALTHY
                for status in observed_statuses
            ):
                verification_status = VerificationStatus.VERIFIED
                summary = (
                    "All targeted resources are currently healthy."
                )

            elif any(
                status in {
                    HealthStatus.UNHEALTHY,
                    HealthStatus.DEGRADED,
                }
                for status in observed_statuses
            ):
                verification_status = VerificationStatus.NOT_VERIFIED
                summary = (
                    "At least one targeted resource remains unhealthy or degraded."
                )

            else:
                verification_status = VerificationStatus.UNKNOWN
                summary = (
                    "Health evidence is incomplete or contains unknown states."
                )

            verification_results.append(
                StepVerificationResult(
                    execution_id=execution_report.execution_id,
                    runbook_id=execution_result.runbook_id,
                    step_id=execution_result.step_id,
                    action_ref=execution_result.action_ref,
                    status=verification_status,
                    component_checks=component_checks,
                    verified_at=self._clock(),
                    summary=summary,
                )
            )

        completed_at = self._clock()
        duration_ms = (perf_counter() - timer_start) * 1000

        return PostExecutionVerificationReport(
            execution_id=execution_report.execution_id,
            step_results=verification_results,
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            error=collection_error,
        )

    def _is_fresh(
        self,
        observed_at: datetime,
        now: datetime,
    ) -> bool:
        """Reject missing-quality timestamps, stale data and future data."""

        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            return False

        age = now - observed_at

        return timedelta(0) <= age <= self._max_snapshot_age

    @staticmethod
    def _skipped_result(
        execution_id,
        execution_result,
        reason: str,
    ) -> StepVerificationResult:
        """Build a result for an operation that cannot be verified."""

        return StepVerificationResult(
            execution_id=execution_id,
            runbook_id=execution_result.runbook_id,
            step_id=execution_result.step_id,
            action_ref=execution_result.action_ref,
            status=VerificationStatus.SKIPPED,
            verified_at=datetime.now(UTC),
            summary=reason,
        )

    @staticmethod
    def _unknown_result(
        execution_id,
        execution_result,
        checks: list[ComponentVerificationResult],
        reason: str,
    ) -> StepVerificationResult:
        """Build a result when verification evidence is insufficient."""

        return StepVerificationResult(
            execution_id=execution_id,
            runbook_id=execution_result.runbook_id,
            step_id=execution_result.step_id,
            action_ref=execution_result.action_ref,
            status=VerificationStatus.UNKNOWN,
            component_checks=checks,
            verified_at=datetime.now(UTC),
            summary=reason,
        )
