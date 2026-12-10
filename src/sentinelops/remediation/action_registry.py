"""Trusted registry of actions allowed in remediation runbooks."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from sentinelops.models.runbook import RunbookStep, RunbookStepType

_ACTION_REF_PATTERN = re.compile(r"^[a-z0-9_.-]{1,128}$")

_ACTION_REQUIRED_STEP_TYPES = {
    RunbookStepType.REMEDIATION,
    RunbookStepType.ROLLBACK,
}


@dataclass(frozen=True, slots=True)
class ActionDefinition:
    """Metadata describing a trusted action. No execution logic is stored here."""

    action_ref: str
    description: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.action_ref, str)
            or not _ACTION_REF_PATTERN.fullmatch(self.action_ref)
        ):
            raise ValueError("Invalid action_ref format.")

        if (
            not isinstance(self.description, str)
            or not self.description.strip()
        ):
            raise ValueError("Action description cannot be empty.")


class ActionRegistry:
    """Allowlist used to validate action references in runbook steps."""

    def __init__(
        self,
        actions: Iterable[ActionDefinition] = (),
    ) -> None:
        self._actions: dict[str, ActionDefinition] = {}

        for action in actions:
            self.register(action)

    def register(self, action: ActionDefinition) -> None:
        """Register a trusted action definition."""

        if not isinstance(action, ActionDefinition):
            raise TypeError("Expected an ActionDefinition.")

        if action.action_ref in self._actions:
            raise ValueError(
                f"Action '{action.action_ref}' is already registered."
            )

        self._actions[action.action_ref] = action

    def get(self, action_ref: str) -> ActionDefinition | None:
        """Return an action definition, or None if it is not registered."""

        return self._actions.get(action_ref)

    def is_registered(self, action_ref: str | None) -> bool:
        """Check whether an action reference belongs to the allowlist."""

        return action_ref is not None and action_ref in self._actions

    @property
    def registered_refs(self) -> tuple[str, ...]:
        """Return all registered references in a stable order."""

        return tuple(sorted(self._actions))

    def validate_step(self, step: RunbookStep) -> None:
        """Reject steps containing missing or unregistered action references."""

        if step.action_ref is None:
            if step.step_type in _ACTION_REQUIRED_STEP_TYPES:
                raise ValueError(
                    f"Step '{step.step_id}' requires a registered action."
                )
            return

        if not self.is_registered(step.action_ref):
            raise ValueError(
                f"Step '{step.step_id}' references unregistered action "
                f"'{step.action_ref}'."
            )

    def validate_steps(self, steps: Iterable[RunbookStep]) -> None:
        """Validate every step in a runbook."""

        for step in steps:
            self.validate_step(step)
