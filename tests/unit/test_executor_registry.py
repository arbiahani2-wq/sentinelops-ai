"""Tests for the controlled executor registry."""

from uuid import uuid4

import pytest

from sentinelops.remediation.action_registry import (
    ActionDefinition,
    ActionRegistry,
)
from sentinelops.remediation.executor_registry import (
    ExecutionRequest,
    ExecutorOutcome,
    ExecutorRegistry,
)


class FakeExecutor:
    """Test executor that performs no real operation."""

    async def execute(self, request: ExecutionRequest) -> ExecutorOutcome:
        return ExecutorOutcome(
            succeeded=True,
            output_summary=f"Simulated action: {request.action_ref}",
        )


def make_action_registry() -> ActionRegistry:
    return ActionRegistry(
        [
            ActionDefinition(
                action_ref="restart_service",
                description="Restart an affected service.",
            ),
            ActionDefinition(
                action_ref="scale_container",
                description="Scale a container.",
            ),
        ]
    )


def make_request(
    action_ref: str = "restart_service",
) -> ExecutionRequest:
    return ExecutionRequest(
        execution_id=uuid4(),
        runbook_id=uuid4(),
        step_id="step_001",
        action_ref=action_ref,
        intent_fingerprint="a" * 64,
    )


def test_register_and_resolve_trusted_executor() -> None:
    registry = ExecutorRegistry(make_action_registry())
    executor = FakeExecutor()

    registry.register("restart_service", executor)

    assert registry.resolve("restart_service") is executor
    assert registry.is_available("restart_service") is True


def test_untrusted_action_cannot_receive_executor() -> None:
    registry = ExecutorRegistry(make_action_registry())

    with pytest.raises(ValueError, match="untrusted action"):
        registry.register("delete_database", FakeExecutor())


def test_trusted_action_without_executor_is_unavailable() -> None:
    registry = ExecutorRegistry(make_action_registry())

    assert registry.is_available("restart_service") is False
    assert registry.resolve("restart_service") is None


def test_duplicate_executor_registration_is_rejected() -> None:
    registry = ExecutorRegistry(make_action_registry())

    registry.register("restart_service", FakeExecutor())

    with pytest.raises(ValueError, match="already registered"):
        registry.register("restart_service", FakeExecutor())


def test_object_without_execute_method_is_rejected() -> None:
    registry = ExecutorRegistry(make_action_registry())

    with pytest.raises(TypeError, match="execute method"):
        registry.register("restart_service", object())


def test_registered_executor_references_are_sorted() -> None:
    registry = ExecutorRegistry(make_action_registry())

    registry.register("scale_container", FakeExecutor())
    registry.register("restart_service", FakeExecutor())

    assert registry.registered_refs == (
        "restart_service",
        "scale_container",
    )


def test_execution_request_preserves_action_identity() -> None:
    request = make_request()

    assert request.action_ref == "restart_service"
    assert request.step_id == "step_001"
    assert len(request.intent_fingerprint) == 64


def test_successful_outcome_cannot_contain_error() -> None:
    with pytest.raises(ValueError, match="cannot contain an error"):
        ExecutorOutcome(
            succeeded=True,
            error="Unexpected failure",
        )


def test_failed_outcome_requires_error_description() -> None:
    with pytest.raises(ValueError, match="requires an error"):
        ExecutorOutcome(succeeded=False)
