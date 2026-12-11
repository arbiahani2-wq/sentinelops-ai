"""Registry connecting trusted actions to controlled executors."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from sentinelops.remediation.action_registry import ActionRegistry


@dataclass(frozen=True, slots=True)
class ExecutionRequest:
    """Minimal execution context passed to a registered executor."""

    execution_id: UUID
    runbook_id: UUID
    step_id: str
    action_ref: str
    intent_fingerprint: str


@dataclass(frozen=True, slots=True)
class ExecutorOutcome:
    """Normalized result returned by an executor."""

    succeeded: bool
    output_summary: str | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        if self.succeeded and self.error is not None:
            raise ValueError(
                "A successful executor outcome cannot contain an error."
            )

        if not self.succeeded and (
            self.error is None or not self.error.strip()
        ):
            raise ValueError(
                "A failed executor outcome requires an error description."
            )


class ActionExecutor(Protocol):
    """Interface implemented by controlled action executors."""

    async def execute(
        self,
        request: ExecutionRequest,
    ) -> ExecutorOutcome:
        """Execute one validated action request."""


class ExecutorRegistry:
    """Allowlist of executor implementations for trusted actions."""

    def __init__(self, action_registry: ActionRegistry) -> None:
        self._action_registry = action_registry
        self._executors: dict[str, ActionExecutor] = {}

    def register(
        self,
        action_ref: str,
        executor: ActionExecutor,
    ) -> None:
        """Register an executor for an already trusted action."""

        if not self._action_registry.is_registered(action_ref):
            raise ValueError(
                f"Cannot register an executor for untrusted action "
                f"'{action_ref}'."
            )

        execute_method = getattr(executor, "execute", None)

        if not isinstance(execute_method, Callable):
            raise TypeError(
                "Executor must implement a callable execute method."
            )

        if action_ref in self._executors:
            raise ValueError(
                f"An executor for action '{action_ref}' is already registered."
            )

        self._executors[action_ref] = executor

    def resolve(self, action_ref: str) -> ActionExecutor | None:
        """Return the executor registered for an action."""

        return self._executors.get(action_ref)

    def is_available(self, action_ref: str | None) -> bool:
        """Check whether a trusted action has a registered executor."""

        return (
            action_ref is not None
            and self._action_registry.is_registered(action_ref)
            and action_ref in self._executors
        )

    @property
    def registered_refs(self) -> tuple[str, ...]:
        """Return executor references in a stable order."""

        return tuple(sorted(self._executors))
