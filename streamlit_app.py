"""BI Chatbot - single Streamlit entry point."""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st
from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings

from bi_chatbot import config, database, models, schema
from bi_chatbot.logging_config import setup_logger
from bi_chatbot.views import (
    render_about,
    render_chat,
    render_setup_panel,
)

load_dotenv()
setup_logger()

st.set_page_config(
    page_title="BI Chatbot",
    page_icon=":material/query_stats:",
    layout="wide",
)


@dataclass(frozen=True)
class Settings:
    dataset: config.DatasetSpec
    schema_mode: str
    model_label: str
    effort: str
    can_chat: bool
    connection: database.ConnectionStatus


def init_session_state() -> None:
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("dataset", config.DEFAULT_DATASET_KEY)
    st.session_state.setdefault("active_dataset", config.DEFAULT_DATASET_KEY)
    st.session_state.setdefault(
        "schema_mode",
        config.DATASETS[config.DEFAULT_DATASET_KEY].default_schema_mode,
    )
    st.session_state.setdefault("model_choice", config.DEFAULT_MODEL)
    st.session_state.setdefault("effort", config.DEFAULT_EFFORT)
    st.session_state.setdefault("pending_prompt", None)


@st.cache_data(ttl="60s")
def get_connection_status(dsn: str | None) -> database.ConnectionStatus:
    return database.check_connection(dsn)


@st.cache_resource
def get_embeddings() -> OpenAIEmbeddings:
    api_key = config.get_api_key("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for RAG embeddings.")
    return OpenAIEmbeddings(model="text-embedding-3-large", api_key=api_key)


@st.cache_resource
def get_schema_index(dataset_key: str) -> schema.SchemaIndex:
    return schema.SchemaIndex(config.DATASETS[dataset_key], get_embeddings())


@st.cache_resource
def get_language_model(model_label: str, effort_label: str):
    return models.build_language_model(model_label, effort_label)


def clear_chat() -> None:
    st.session_state.messages = []
    st.session_state.pending_prompt = None
    st.session_state.suggestion_choice = None
    st.toast("Chat cleared")


def render_sidebar() -> Settings:
    with st.sidebar:
        dataset_key = st.selectbox(
            "Dataset",
            list(config.DATASETS),
            format_func=lambda key: config.DATASETS[key].label,
            key="dataset",
        )
        dataset = config.DATASETS[dataset_key]

        if st.session_state.get("active_dataset") != dataset_key:
            st.session_state.messages = []
            st.session_state.pending_prompt = None
            st.session_state.pop("suggestion_choice", None)
            st.session_state.active_dataset = dataset_key
            st.session_state.schema_mode = dataset.default_schema_mode
            st.rerun()

        openai_available = bool(config.get_api_key("OPENAI_API_KEY"))
        if not openai_available:
            st.session_state.schema_mode = "Full schema"

        schema_options = ["RAG", "Full schema"] if openai_available else ["Full schema"]
        st.segmented_control(
            "Schema context",
            schema_options,
            key="schema_mode",
        )
        if openai_available:
            st.caption(
                "RAG retrieves the most relevant schema sections; full schema "
                "sends the whole document."
            )
        else:
            st.caption(
                "Add `OPENAI_API_KEY` to enable RAG. Full schema works with "
                "Claude alone."
            )

        model_label = st.selectbox("Model", list(models.MODELS), key="model_choice")
        model_spec = models.MODELS[model_label]

        effort_options = [level.title() for level in model_spec.effort_levels]
        if st.session_state.effort not in effort_options:
            st.session_state.effort = model_spec.default_effort.title()
        st.segmented_control(
            "Reasoning effort",
            effort_options,
            key="effort",
        )
        st.caption(
            "Effort controls SQL-generation depth. Narration always uses the "
            "cheap path."
        )

        can_chat = bool(config.get_api_key(model_spec.api_key_env))
        if not can_chat:
            st.error(
                f"{model_spec.api_key_env} is not configured. Add it to your "
                ".env file or Streamlit secrets."
            )

        status = get_connection_status(config.get_secret("DATABASE_URL"))
        if status.ok:
            version = (status.server_version or "").split(",")[0][:40]
            detail = f"{status.latency_ms} ms"
            if version:
                detail = f"{version} · {detail}"
            st.caption(f":material/check_circle: Connected · {detail}")
        else:
            st.caption(f":material/error: {status.message}")

        if st.button("Test connection", icon=":material/refresh:"):
            get_connection_status.clear()
            st.rerun()

        st.button(
            "Clear chat",
            icon=":material/delete_sweep:",
            type="tertiary",
            on_click=clear_chat,
        )

        with st.expander("About", icon=":material/info:"):
            render_about()

    return Settings(
        dataset=dataset,
        schema_mode=st.session_state.schema_mode,
        model_label=model_label,
        effort=st.session_state.effort,
        can_chat=can_chat,
        connection=status,
    )


def render_header(settings: Settings) -> None:
    st.title("BI Chatbot")
    st.caption(
        "Ask your PostgreSQL data in plain English. Get SQL, results, and a "
        "written analysis."
    )

    with st.container(horizontal=True):
        st.badge(
            settings.dataset.label,
            icon=":material/database:",
            color="blue",
        )
        st.badge(
            settings.schema_mode,
            icon=":material/schema:",
            color="violet" if settings.schema_mode == "RAG" else "gray",
        )
        st.badge(
            f"{settings.model_label} · {settings.effort}",
            icon=":material/model_training:",
            color="green",
        )
        st.badge(
            "Connected" if settings.connection.ok else "Offline",
            icon=(
                ":material/check_circle:"
                if settings.connection.ok
                else ":material/error:"
            ),
            color="green" if settings.connection.ok else "red",
        )


init_session_state()
settings = render_sidebar()
render_header(settings)

dsn = config.get_secret("DATABASE_URL")
if not dsn:
    render_setup_panel(
        "DATABASE_URL is not configured",
        "The app needs a PostgreSQL connection string before it can answer questions.",
        [
            "DATABASE_URL=postgresql://user:password@host/database?sslmode=require",
            "OPENAI_API_KEY=sk-...",
            "ANTHROPIC_API_KEY=sk-ant-...",
        ],
    )
    st.stop()

if not settings.connection.ok:
    render_setup_panel(
        "Database connection failed",
        settings.connection.message,
    )
    st.stop()

if not settings.can_chat:
    render_chat(
        settings.dataset,
        settings.schema_mode,
        None,
        None,
        None,
        can_chat=False,
    )
    st.stop()

try:
    sql_model = get_language_model(settings.model_label, settings.effort)
    cheap_model = get_language_model(settings.model_label, "None")
except models.MissingAPIKeyError as exc:
    render_setup_panel("Model key is missing", str(exc))
    st.stop()

schema_index = None
if settings.schema_mode == "RAG":
    try:
        schema_index = get_schema_index(settings.dataset.key)
    except Exception as exc:  # noqa: BLE001 - surface setup errors without a traceback
        render_setup_panel(
            "Could not prepare the schema index",
            f"{exc} Add OPENAI_API_KEY or switch to Full schema.",
        )
        st.stop()

render_chat(
    settings.dataset,
    settings.schema_mode,
    schema_index,
    sql_model,
    cheap_model,
    can_chat=True,
)
