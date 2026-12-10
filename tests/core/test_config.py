import pytest
from pydantic import ValidationError

from sentinelops.core.config import Settings


def test_ollama_is_disabled_by_default():
    settings = Settings(_env_file=None)
    assert settings.ollama_enabled is False


def test_ollama_default_configuration():
    settings = Settings(_env_file=None)

    assert settings.ollama_base_url == "http://172.25.160.1:11434"
    assert settings.ollama_model == "qwen3.5:2b"
    assert settings.ollama_timeout_seconds == 90.0
    assert settings.ollama_num_predict == 1000


def test_ollama_configuration_can_be_overridden():
    settings = Settings(
        _env_file=None,
        ollama_enabled=True,
        ollama_base_url="http://localhost:11434",
        ollama_timeout_seconds=60,
        ollama_num_predict=500,
    )

    assert settings.ollama_enabled is True
    assert settings.ollama_base_url == "http://localhost:11434"
    assert settings.ollama_timeout_seconds == 60
    assert settings.ollama_num_predict == 500


def test_rejects_invalid_ollama_timeout():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ollama_timeout_seconds=0)


def test_rejects_invalid_num_predict():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ollama_num_predict=0)
