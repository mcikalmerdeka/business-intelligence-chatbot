from pathlib import Path

from streamlit.testing.v1 import AppTest

from bi_chatbot.database import ConnectionStatus
from bi_chatbot.pipeline import PipelineResult

APP_PATH = Path(__file__).resolve().parents[1] / "streamlit_app.py"


def _chat_harness():
    import streamlit as st

    from bi_chatbot.config import DATASETS
    from bi_chatbot.views.chat import render_chat

    st.session_state.setdefault("model_choice", "GPT-6 Luna")
    st.session_state.setdefault("effort", "Low")
    render_chat(DATASETS["sales"], "Full schema", None, object(), object(), True)


def _assistant_turn(content: str, message_id: str) -> dict:
    return {
        "role": "assistant",
        "content": content,
        "sql": "SELECT 1 AS n",
        "columns": ["n"],
        "rows": [[1]],
        "row_count": 1,
        "truncated": False,
        "duration_ms": 5,
        "schema_mode": "Full schema",
        "schema_chunks": [],
        "dataset_key": "sales",
        "model_label": "GPT-6 Luna",
        "message_id": message_id,
    }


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
    assert any(group.label == "Suggested questions" for group in app.button_group)
    assert any("PostgreSQL 16" in str(caption.value) for caption in app.caption)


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


def test_two_same_row_count_turns_do_not_collide(monkeypatch):
    configured_env(monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["dataset"] = "sales"
    app.session_state["active_dataset"] = "sales"
    app.session_state["schema_mode"] = "Full schema"
    app.session_state["messages"] = [
        {"role": "user", "content": "First question"},
        _assistant_turn("First answer", "turn-one"),
        {"role": "user", "content": "Second question"},
        _assistant_turn("Second answer", "turn-two"),
    ]
    app.run()

    assert not app.exception


def test_suggestion_keeps_chat_input_and_answer_visible(monkeypatch):
    import bi_chatbot.views.chat as chat_view

    def fake_ask(*args, **kwargs):
        return PipelineResult(
            answer="The answer",
            sql="SELECT 1 AS n",
            columns=("n",),
            rows=((1,),),
            row_count=1,
            truncated=False,
            duration_ms=5,
            standalone_question="How many?",
            schema_mode="Full schema",
            schema_chunks=(),
        )

    monkeypatch.setattr(chat_view, "render_onboarding", lambda dataset: "How many?")
    monkeypatch.setattr(chat_view, "ask_database", fake_ask)

    app = AppTest.from_function(_chat_harness, default_timeout=60)
    app.run()

    assert not app.exception
    assert app.chat_input
    assert any("The answer" in str(markdown.value) for markdown in app.markdown)
    assert app.status
    assert all(
        "The answer" not in str(getattr(child, "value", ""))
        for child in app.status[0].children.values()
    )
