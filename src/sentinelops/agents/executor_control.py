"""Executor-Control agent coordinating execution and post-execution verification."""

from collections.abc import Mapping
from uuid import UUID

from sentinelops.models.execution import (
    ApprovalDecision,
    ExecutionMode,
)
from sentinelops.models.executor_control import ExecutorControlReport
from sentinelops.models.runbook import RunbookReport
from sentinelops.remediation.execution_engine import ExecutionEngine
from sentinelops.remediation.post_execution_verifier import (
    PostExecutionVerifier,
)


class ExecutorControlAgent:
    """Coordinate safe runbook execution and post-execution verification."""

    def __init__(
        self,
        execution_engine: ExecutionEngine,
        verifier: PostExecutionVerifier | None = None,
    ) -> None:
        self._execution_engine = execution_engine
        self._verifier = verifier

    async def run(
        self,
        runbooks: list[RunbookReport],
        *,
        mode: ExecutionMode = ExecutionMode.DRY_RUN,
        approvals: Mapping[
            tuple[UUID, str],
            ApprovalDecision,
        ] | None = None,
    ) -> ExecutorControlReport:
        """Execute runbooks and verify infrastructure after LIVE execution."""

        if mode == ExecutionMode.LIVE and self._verifier is None:
            raise ValueError(
                "LIVE execution requires a post-execution verifier."
            )

        execution_report = await self._execution_engine.execute(
            runbooks,
            mode=mode,
            approvals=approvals,
        )

        verification_report = None

        if mode == ExecutionMode.LIVE:
            verification_report = await self._verifier.verify(
                execution_report,
                runbooks,
            )

        return ExecutorControlReport(
            execution_report=execution_report,
            verification_report=verification_report,
        )
