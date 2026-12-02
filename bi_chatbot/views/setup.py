"""Shared setup panel for missing keys or an unreachable database."""

from __future__ import annotations

import streamlit as st


def render_setup_panel(
    title: str,
    message: str,
    env_lines: list[str] | None = None,
) -> None:
    """Render an actionable setup panel instead of a traceback."""
    st.error(title, icon=":material/settings:")
    st.caption(message)

    if env_lines:
        st.code("\n".join(env_lines), language="bash")
        st.caption(
            "Create a `.env` file in the project root or add these values to "
            "Streamlit secrets."
        )
