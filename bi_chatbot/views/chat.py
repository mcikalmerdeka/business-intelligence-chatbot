"""Chat history, prompt handling, and answer rendering."""

from __future__ import annotations

import uuid

import streamlit as st

from bi_chatbot import config

from ..database import DatabaseError
from ..logging_config import get_logger
from ..pipeline import PipelineError, ask_database
from ..schema import SchemaError
from ..ui import escape_currency, render_result_card, render_schema_context, render_sql
from .onboarding import render_onboarding, render_suggestions

logger = get_logger("chat")


def _process_prompt(
    prompt: str,
    dataset,
    schema_mode: str,
    schema_index,
    sql_model,
    cheap_model,
) -> None:
    st.session_state.messages.append({"role": "user", "content": prompt})

    with st.chat_message("user"):
        st.markdown(prompt)

    history = st.session_state.messages[:-1]

    with st.chat_message("assistant"):
        status = st.status("Working through your question.", expanded=False)
        try:
            with status:
                result = ask_database(
                    prompt,
                    dataset=dataset,
                    schema_mode=schema_mode,
                    schema_index=schema_index,
                    sql_model=sql_model,
                    cheap_model=cheap_model,
                    dsn=config.get_secret("DATABASE_URL") or "",
                    chat_history=history,
                    on_status=lambda message: status.update(label=message),
                )
        except (PipelineError, SchemaError, DatabaseError) as exc:
            logger.exception("Question failed")
            status.update(label="Could not answer", state="error")
            st.error(str(exc))
            failed_sql = getattr(exc, "sql", None)
            if failed_sql:
                render_sql(failed_sql)
            return
        except Exception as exc:
            logger.exception("Unexpected question failure")
            status.update(label="Could not answer", state="error")
            st.error(f"Unexpected error: {exc}")
            return

        status.update(label="Answer ready", state="complete")
        st.markdown(escape_currency(result.answer))
        st.caption(
            f"{st.session_state.model_choice} · "
            f"{st.session_state.effort} · {result.schema_mode}"
        )

        message = {
            "role": "assistant",
            "content": result.answer,
            "sql": result.sql,
            "columns": list(result.columns),
            "rows": [list(row) for row in result.rows],
            "row_count": result.row_count,
            "truncated": result.truncated,
            "duration_ms": result.duration_ms,
            "schema_mode": result.schema_mode,
            "schema_chunks": [
                {"title": chunk.title, "content": chunk.content}
                for chunk in result.schema_chunks
            ],
            "dataset_key": dataset.key,
            "model_label": st.session_state.model_choice,
            "message_id": uuid.uuid4().hex,
        }

        render_result_card(message)
        render_sql(result.sql)
        render_schema_context(message["schema_chunks"])

    st.session_state.messages.append(message)


def render_chat(
    dataset,
    schema_mode: str,
    schema_index,
    sql_model,
    cheap_model,
    can_chat: bool,
) -> None:
    """Render the conversation and handle the next turn."""
    st.session_state.setdefault("messages", [])

    for message in st.session_state.messages:
        if message["role"] == "assistant" and not message.get("message_id"):
            message["message_id"] = uuid.uuid4().hex
        with st.chat_message(message["role"]):
            st.markdown(escape_currency(message["content"]))
            if message["role"] == "assistant" and message.get("sql"):
                render_result_card(message)
                render_sql(message["sql"])
                if message.get("schema_chunks"):
                    render_schema_context(message["schema_chunks"])

    if not st.session_state.messages:
        render_onboarding(dataset, can_chat)
    else:
        render_suggestions(dataset, can_chat)

    pending_prompt = st.session_state.pop("pending_prompt", None)
    if pending_prompt:
        if can_chat:
            _process_prompt(
                pending_prompt,
                dataset,
                schema_mode,
                schema_index,
                sql_model,
                cheap_model,
            )
        else:
            st.caption(
                "Configure the selected model's API key before running a question."
            )

    prompt = st.chat_input(
        "Ask a question about this dataset.",
        disabled=not can_chat,
    )
    if prompt:
        _process_prompt(
            prompt,
            dataset,
            schema_mode,
            schema_index,
            sql_model,
            cheap_model,
        )

    if not can_chat:
        st.caption(
            "Chat is disabled because the selected model's API key is missing. "
            "Choose another model or add the key to `.env`."
        )
