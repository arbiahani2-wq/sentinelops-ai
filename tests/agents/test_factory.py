from sentinelops.agents.factory import (
    create_runbook_generator_agent,
    create_sentinelops_orchestrator,
)
from sentinelops.core.config import Settings
from sentinelops.llm import OllamaClient, RunbookEnricher
from sentinelops.remediation.action_registry import (
    ActionDefinition,
    ActionRegistry,
)


def test_factory_keeps_deterministic_mode_by_default(monkeypatch):
    settings = Settings(_env_file=None)

    monkeypatch.setattr(
        "sentinelops.agents.factory.get_settings",
        lambda: settings,
    )

    agent = create_runbook_generator_agent()

    assert agent._enricher is None


def test_factory_creates_ollama_enricher_when_enabled(monkeypatch):
    settings = Settings(
        _env_file=None,
        ollama_enabled=True,
        ollama_base_url="http://172.25.160.1:11434",
        ollama_model="qwen3.5:2b",
        ollama_timeout_seconds=90,
        ollama_num_predict=1000,
    )

    monkeypatch.setattr(
        "sentinelops.agents.factory.get_settings",
        lambda: settings,
    )

    agent = create_runbook_generator_agent()

    assert isinstance(agent._enricher, RunbookEnricher)
    assert isinstance(agent._enricher._client, OllamaClient)

    client = agent._enricher._client

    assert client._base_url == "http://172.25.160.1:11434"
    assert client._model == "qwen3.5:2b"
    assert client._timeout_seconds == 90
    assert client._num_predict == 1000


def test_explicit_enricher_takes_priority_over_settings(monkeypatch):
    class FakeEnricher:
        async def enrich(self, runbooks):
            return runbooks

    fake_enricher = FakeEnricher()

    def unexpected_settings_call():
        raise AssertionError(
            "Settings should not be loaded when an enricher is injected."
        )

    monkeypatch.setattr(
        "sentinelops.agents.factory.get_settings",
        unexpected_settings_call,
    )

    agent = create_runbook_generator_agent(
        enricher=fake_enricher,
    )

    assert agent._enricher is fake_enricher



def test_factory_injects_action_registry(monkeypatch):
    settings = Settings(_env_file=None)

    monkeypatch.setattr(
        "sentinelops.agents.factory.get_settings",
        lambda: settings,
    )

    registry = ActionRegistry(
        [
            ActionDefinition(
                action_ref="restart_service",
                description="Restart an affected service.",
            )
        ]
    )

    agent = create_runbook_generator_agent(
        action_registry=registry,
    )

    assert agent._action_registry is registry
    assert agent._action_registry.is_registered("restart_service")





def test_orchestrator_factory_forwards_action_registry(monkeypatch):
    registry = ActionRegistry(
        [
            ActionDefinition(
                action_ref="restart_service",
                description="Restart an affected service.",
            )
        ]
    )

    captured = {}

    def fake_runbook_factory(
        *,
        catalog=None,
        enricher=None,
        action_registry=None,
    ):
        captured["action_registry"] = action_registry
        return object()

    monkeypatch.setattr(
        "sentinelops.agents.factory.create_anomaly_detector_agent",
        lambda *args, **kwargs: object(),
    )
    monkeypatch.setattr(
        "sentinelops.agents.factory.create_diagnostician_agent",
        lambda **kwargs: object(),
    )
    monkeypatch.setattr(
        "sentinelops.agents.factory.create_runbook_generator_agent",
        fake_runbook_factory,
    )

    create_sentinelops_orchestrator(
        prometheus_client=object(),
        action_registry=registry,
    )

    assert captured["action_registry"] is registry


def test_orchestrator_factory_disables_executor_control_by_default(
    monkeypatch,
):
    monkeypatch.setattr(
        "sentinelops.agents.factory.create_anomaly_detector_agent",
        lambda *args, **kwargs: object(),
    )
    monkeypatch.setattr(
        "sentinelops.agents.factory.create_diagnostician_agent",
        lambda **kwargs: object(),
    )
    monkeypatch.setattr(
        "sentinelops.agents.factory.create_runbook_generator_agent",
        lambda **kwargs: object(),
    )

    orchestrator = create_sentinelops_orchestrator(
        prometheus_client=object(),
    )

    assert orchestrator._executor_control_agent is None


def test_orchestrator_factory_shares_action_registry_with_agent_4(
    monkeypatch,
):
    registry = ActionRegistry(
        [
            ActionDefinition(
                action_ref="restart_service",
                description="Restart an affected service.",
            )
        ]
    )

    class FakeRunbookGenerator:
        def __init__(self, action_registry):
            self._action_registry = action_registry

    monkeypatch.setattr(
        "sentinelops.agents.factory.create_anomaly_detector_agent",
        lambda *args, **kwargs: object(),
    )
    monkeypatch.setattr(
        "sentinelops.agents.factory.create_diagnostician_agent",
        lambda **kwargs: object(),
    )
    monkeypatch.setattr(
        "sentinelops.agents.factory.create_runbook_generator_agent",
        lambda *, catalog=None, enricher=None, action_registry=None:
            FakeRunbookGenerator(action_registry),
    )

    orchestrator = create_sentinelops_orchestrator(
        prometheus_client=object(),
        action_registry=registry,
        enable_executor_control=True,
    )

    agent_4 = orchestrator._executor_control_agent

    assert agent_4 is not None
    assert orchestrator._runbook_generator._action_registry is registry
    assert agent_4._execution_engine._action_registry is registry
    assert agent_4._execution_engine._executor_registry._executors == {}
