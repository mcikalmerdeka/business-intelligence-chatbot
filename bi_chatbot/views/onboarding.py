"""First-run dataset overview and suggested questions."""

from __future__ import annotations

import streamlit as st

from ..config import DatasetSpec


def _queue_suggestion() -> None:
    """Move the selected pill into pending state and clear the widget."""
    choice = st.session_state.get("suggestion_choice")
    if choice:
        st.session_state.pending_prompt = choice
        st.session_state.suggestion_choice = None


def _render_question_pills(dataset: DatasetSpec, can_chat: bool) -> None:
    st.pills(
        "Suggested questions",
        dataset.example_questions,
        label_visibility="collapsed",
        key="suggestion_choice",
        on_change=_queue_suggestion,
        disabled=not can_chat,
    )


def render_suggestions(dataset: DatasetSpec, can_chat: bool) -> None:
    """Render a compact suggestions block after the conversation has started."""
    with st.expander("Suggested questions", icon=":material/lightbulb:"):
        _render_question_pills(dataset, can_chat)


def render_onboarding(dataset: DatasetSpec, can_chat: bool) -> None:
    """Render the dataset card, suggested questions, and workflow guidance."""
    with st.container(border=True):
        st.subheader(dataset.label)
        st.caption(dataset.description)

        with st.container(horizontal=True):
            st.badge(
                f"{dataset.schema_prefix} schema",
                icon=":material/schema:",
                color="blue",
            )
            st.badge(
                f"{dataset.table_count} table(s)",
                icon=":material/table_chart:",
                color="gray",
            )
            st.badge(
                dataset.default_schema_mode,
                icon=":material/tune:",
                color="violet",
            )

        _render_question_pills(dataset, can_chat)

        with st.expander("More example questions", icon=":material/lightbulb:"):
            st.markdown("**Try these**")
            for question in dataset.example_questions:
                st.markdown(f"- {question}")
            st.markdown("**Follow-ups**")
            for question in dataset.follow_up_questions:
                st.markdown(f"- {question}")

        with st.expander("How it works", icon=":material/route:"):
            st.markdown(
                "1. **Rewrite** the question when it follows an earlier turn.\n"
                "2. **Select schema** with RAG retrieval or the full document.\n"
                "3. **Generate SQL** with the selected model, then validate it.\n"
                "4. **Execute read-only** with a statement timeout and row cap.\n"
                "5. **Summarize** the rows and show the SQL and schema evidence."
            )
