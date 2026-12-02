from pathlib import Path

from streamlit.testing.v1 import AppTest

from bi_chatbot.database import ConnectionStatus

APP_PATH = Path(__file__).resolve().parents[1] / "streamlit_app.py"


def configured_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test")
    monkeypatch.setattr(
        "bi_chatbot.config.get_secret",
        lambda name: {
            "OPENAI_API_KEY": "test-key",
            "ANTHROPIC_API_KEY": "test-key",
            "DATABASE_URL": "postgresql://test",
        }.get(name),
    )
    monkeypatch.setattr("bi_chatbot.models.get_api_key", lambda name: "test-key")
    monkeypatch.setattr(
        "bi_chatbot.database.check_connection",
        lambda dsn: ConnectionStatus(True, "ok", 5, "PostgreSQL 16"),
    )


def test_app_boots_onboarding(monkeypatch):
    configured_env(monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["dataset"] = "sales"
    app.session_state["active_dataset"] = "sales"
    app.session_state["schema_mode"] = "Full schema"
    app.run()

    assert not app.exception
    assert app.title[0].value == "BI Chatbot"
    assert app.selectbox
    assert app.chat_input
    assert app.button_group


def test_app_without_database_url_shows_setup(monkeypatch):
    configured_env(monkeypatch)
    monkeypatch.setattr(
        "bi_chatbot.config.get_secret",
        lambda name: None if name == "DATABASE_URL" else "test-key",
    )
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()

    assert not app.exception
    assert any("DATABASE_URL" in str(block.value) for block in app.error)


def test_app_without_anthropic_key_shows_model_error(monkeypatch):
    configured_env(monkeypatch)
    monkeypatch.setattr(
        "bi_chatbot.config.get_secret",
        lambda name: None if name == "ANTHROPIC_API_KEY" else "test-key",
    )
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["dataset"] = "sales"
    app.session_state["active_dataset"] = "sales"
    app.session_state["schema_mode"] = "Full schema"
    app.session_state["model_choice"] = "Claude Haiku 5.5"
    app.run()

    assert not app.exception
    assert any("ANTHROPIC_API_KEY" in str(block.value) for block in app.error)


def test_rag_without_openai_key_falls_back_to_full_schema(monkeypatch):
    configured_env(monkeypatch)
    monkeypatch.setattr(
        "bi_chatbot.config.get_secret",
        lambda name: None if name == "OPENAI_API_KEY" else "test-key",
    )
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["dataset"] = "sales"
    app.session_state["active_dataset"] = "sales"
    app.session_state["schema_mode"] = "RAG"
    app.session_state["model_choice"] = "Claude Haiku 5.5"
    app.run()

    assert not app.exception
    assert any("OPENAI_API_KEY" in str(caption.value) for caption in app.caption)
