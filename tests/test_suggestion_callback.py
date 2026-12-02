from streamlit.testing.v1 import AppTest


def _callback_harness():
    import streamlit as st

    from bi_chatbot.views.onboarding import _queue_suggestion

    st.session_state["suggestion_choice"] = "Question"
    _queue_suggestion()
    st.write(f"pending={st.session_state.get('pending_prompt')}")
    st.write(f"choice={st.session_state.get('suggestion_choice')}")


def test_queue_suggestion_moves_selection_to_pending():
    app = AppTest.from_function(_callback_harness, default_timeout=30)
    app.run()

    assert not app.exception
    values = [markdown.value for markdown in app.markdown]
    assert "pending=Question" in values
    assert "choice=None" in values
