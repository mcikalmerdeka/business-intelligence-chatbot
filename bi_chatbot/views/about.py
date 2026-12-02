"""About and model-card content."""

from __future__ import annotations

import streamlit as st


def render_about() -> None:
    """Render the model card, workflow, privacy notes, and limitations."""
    st.markdown("**Model card**")
    st.markdown(
        "- **GPT-6 Luna** — `gpt-6-luna` (OpenAI)\n"
        "- **Claude Haiku 5.5** — `claude-haiku-5-5` (Anthropic)\n"
        "- **Reasoning effort** — None / Low / Medium / High; default Low\n"
        "- **Embeddings** — `text-embedding-3-large` (OpenAI, RAG mode only)\n"
        "- **Execution** — PostgreSQL, read-only, 15s timeout, 500-row cap"
    )

    st.markdown("**Workflow**")
    st.markdown(
        "1. Rewrite follow-ups into a standalone question.\n"
        "2. Retrieve relevant schema sections or use the full document.\n"
        "3. Generate one SQL statement at the selected effort.\n"
        "4. Validate it, execute it, and repair once if it fails.\n"
        "5. Narrate the result with the cheap model path."
    )

    st.markdown("**Privacy**")
    st.markdown(
        "- Questions, generated SQL, and result previews are sent to the "
        "selected model provider.\n"
        "- RAG mode sends schema chunks to OpenAI for embeddings.\n"
        "- The database URL stays server-side and is never shown in the UI."
    )

    st.markdown("**Limitations**")
    st.markdown(
        "- Model-generated SQL can be wrong; the SQL expander is the evidence.\n"
        "- Queries cannot modify data.\n"
        "- Detail results are capped at 500 rows; aggregations are unaffected.\n"
        "- Auto-charts are simple raw-row views, not designed dashboards."
    )

    st.markdown("**Author**")
    st.markdown(
        "Developed by **Muhammad Cikal Merdeka**\n\n"
        "[Email](mailto:mcikalmerdeka@gmail.com) · "
        "[GitHub](https://github.com/mcikalmerdeka) · "
        "[LinkedIn](https://www.linkedin.com/in/mcikalmerdeka)"
    )
    st.caption(
        "Switch between light and dark themes from the app menu "
        "(⋮ → Settings → Theme)."
    )
