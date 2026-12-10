from sentinelops.agents.factory import create_runbook_generator_agent
from sentinelops.core.config import Settings
from sentinelops.llm import OllamaClient, RunbookEnricher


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
