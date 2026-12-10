"""Tests for the trusted action registry."""

import pytest

from sentinelops.models.runbook import (
    RunbookRiskLevel,
    RunbookStep,
    RunbookStepType,
)
from sentinelops.remediation.action_registry import (
    ActionDefinition,
    ActionRegistry,
)


def make_step(
    step_type: RunbookStepType = RunbookStepType.OBSERVATION,
    action_ref: str | None = None,
) -> RunbookStep:
    return RunbookStep(
        step_id="test_001",
        title="Inspect service",
        step_type=step_type,
        description="Inspect the service state.",
        instructions=["Inspect the service."],
        expected_results=["Service state is documented."],
        risk_level=RunbookRiskLevel.MEDIUM,
        action_ref=action_ref,
    )


def test_registry_is_empty_by_default() -> None:
    registry = ActionRegistry()

    assert registry.registered_refs == ()
    assert registry.is_registered("restart_service") is False


def test_register_and_retrieve_action() -> None:
    action = ActionDefinition(
        action_ref="restart_service",
        description="Restart a service.",
    )
    registry = ActionRegistry([action])

    assert registry.is_registered("restart_service") is True
    assert registry.get("restart_service") == action


def test_duplicate_registration_is_rejected() -> None:
    action = ActionDefinition(
        action_ref="restart_service",
        description="Restart a service.",
    )
    registry = ActionRegistry([action])

    with pytest.raises(ValueError, match="already registered"):
        registry.register(action)


def test_invalid_action_reference_is_rejected() -> None:
    with pytest.raises(ValueError, match="Invalid action_ref"):
        ActionDefinition(
            action_ref="Restart-Service",
            description="Restart a service.",
        )


def test_unregistered_action_reference_is_rejected() -> None:
    registry = ActionRegistry()
    step = make_step(
        step_type=RunbookStepType.REMEDIATION,
        action_ref="restart_service",
    )

    with pytest.raises(ValueError, match="unregistered action"):
        registry.validate_step(step)


def test_registered_action_reference_is_accepted() -> None:
    action = ActionDefinition(
        action_ref="restart_service",
        description="Restart a service.",
    )
    registry = ActionRegistry([action])

    step = make_step(
        step_type=RunbookStepType.REMEDIATION,
        action_ref="restart_service",
    )

    registry.validate_step(step)


def test_observation_without_action_reference_is_accepted() -> None:
    registry = ActionRegistry()
    step = make_step()

    registry.validate_step(step)
