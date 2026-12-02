"""First-run dataset overview and suggested questions."""

from __future__ import annotations

import streamlit as st

from ..config import DatasetSpec


def render_onboarding(dataset: DatasetSpec) -> str | None:
    """Render the dataset card and return a selected suggested question."""
    selected: str | None = None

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

        selected = st.pills(
            "Suggested questions",
            dataset.example_questions,
            label_visibility="collapsed",
        )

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

    return selected
