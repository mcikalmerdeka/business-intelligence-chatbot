from pathlib import Path

from streamlit.testing.v1 import AppTest

from bi_chatbot.database import ConnectionStatus
from bi_chatbot.pipeline import PipelineResult

APP_PATH = Path(__file__).resolve().parents[1] / "streamlit_app.py"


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


def test_history_escapes_currency_for_markdown(monkeypatch):
    configured_env(monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["dataset"] = "sales"
    app.session_state["active_dataset"] = "sales"
    app.session_state["schema_mode"] = "Full schema"
    app.session_state["messages"] = [
        {"role": "user", "content": "Total sales?"},
        _assistant_turn("Sales were **$3,468** in 2003", "turn-currency"),
    ]
    app.run()

    assert not app.exception
    assert any(r"\$3,468" in str(markdown.value) for markdown in app.markdown)


def test_pending_suggestions_run_and_templates_remain(monkeypatch):
    import bi_chatbot.views.chat as chat_view

    def fake_ask(prompt, **kwargs):
        return PipelineResult(
            answer=f"answered: {prompt}",
            sql="SELECT 1 AS n",
            columns=("n",),
            rows=((1,),),
            row_count=1,
            truncated=False,
            duration_ms=5,
            standalone_question=prompt,
            schema_mode="Full schema",
            schema_chunks=(),
        )

    configured_env(monkeypatch)
    monkeypatch.setattr(chat_view, "ask_database", fake_ask)

    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["dataset"] = "sales"
    app.session_state["active_dataset"] = "sales"
    app.session_state["schema_mode"] = "Full schema"
    app.session_state["pending_prompt"] = "First template"
    app.run()

    assert not app.exception
    assert app.chat_input
    assert any("answered: First template" in str(markdown.value) for markdown in app.markdown)
    assert any(group.label == "Suggested questions" for group in app.button_group)
    assert any("Sales (single table)" in str(item.value) for item in app.subheader)
    assert any("**Try these**" in str(markdown.value) for markdown in app.markdown)
    assert all(
        "answered:" not in str(getattr(child, "value", ""))
        for child in app.status[0].children.values()
    )

    # A second template question after the first answer: start a fresh AppTest
    # with the first turn already in history (AppTest cannot serialize a
    # single-select pill widget with a None value across runs).
    second = AppTest.from_file(str(APP_PATH), default_timeout=60)
    second.session_state["dataset"] = "sales"
    second.session_state["active_dataset"] = "sales"
    second.session_state["schema_mode"] = "Full schema"
    second.session_state["messages"] = list(app.session_state["messages"])
    second.session_state["pending_prompt"] = "Second template"
    second.run()

    assert not second.exception
    assert len(second.session_state["messages"]) == 4
    assert any(
        "answered: Second template" in str(markdown.value)
        for markdown in second.markdown
    )
    assert any(group.label == "Suggested questions" for group in second.button_group)
    assert any("Sales (single table)" in str(item.value) for item in second.subheader)
    assert any("**Try these**" in str(markdown.value) for markdown in second.markdown)
