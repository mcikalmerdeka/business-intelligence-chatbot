import pytest

from bi_chatbot import models
from bi_chatbot.models import MODELS, MissingAPIKeyError, build_language_model


def test_registry_is_cloud_only():
    assert set(MODELS) == {"GPT-6 Luna", "Claude Haiku 5.5"}
    assert MODELS["GPT-6 Luna"].model_id == "gpt-6-luna"
    assert MODELS["Claude Haiku 5.5"].model_id == "claude-haiku-5-5"


@pytest.mark.parametrize(
    ("effort", "expected"),
    [("None", "none"), ("Low", "low"), ("Medium", "medium"), ("High", "high")],
)
def test_openai_effort_mapping(monkeypatch, effort, expected):
    captured = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(models, "ChatOpenAI", FakeChatOpenAI)
    monkeypatch.setattr(models, "get_api_key", lambda name: "test-key")

    build_language_model("GPT-6 Luna", effort)

    assert captured["model"] == "gpt-6-luna"
    assert captured["reasoning_effort"] == expected
    assert captured["max_tokens"] == 8192
    assert "temperature" not in captured


@pytest.mark.parametrize(
    ("effort", "expected_effort", "expected_thinking"),
    [
        ("None", "low", {"type": "disabled"}),
        ("Low", "low", None),
        ("Medium", "medium", None),
        ("High", "high", None),
    ],
)
def test_anthropic_effort_mapping(monkeypatch, effort, expected_effort, expected_thinking):
    captured = {}

    class FakeChatAnthropic:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(models, "ChatAnthropic", FakeChatAnthropic)
    monkeypatch.setattr(models, "get_api_key", lambda name: "test-key")

    build_language_model("Claude Haiku 5.5", effort)

    assert captured["model"] == "claude-haiku-5-5"
    assert captured["effort"] == expected_effort
    assert captured.get("thinking") == expected_thinking
    assert captured["max_tokens"] == 8192
    assert "temperature" not in captured


def test_missing_key_raises(monkeypatch):
    monkeypatch.setattr(models, "get_api_key", lambda name: None)
    with pytest.raises(MissingAPIKeyError):
        build_language_model("GPT-6 Luna", "Low")


def test_unknown_model_raises(monkeypatch):
    monkeypatch.setattr(models, "get_api_key", lambda name: "test-key")
    with pytest.raises(ValueError):
        build_language_model("Unknown", "Low")
