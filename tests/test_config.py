from bi_chatbot.config import (
    DATASETS,
    DEFAULT_DATASET_KEY,
    PROJECT_ROOT,
    get_secret,
)
from bi_chatbot.logging_config import setup_logger


def test_dataset_registry_is_complete():
    assert set(DATASETS) == {"sales", "olist", "wrs"}
    assert DEFAULT_DATASET_KEY == "olist"


def test_dataset_schema_paths_exist():
    for spec in DATASETS.values():
        assert spec.schema_path.exists(), spec.schema_path
        assert spec.schema_path.is_relative_to(PROJECT_ROOT)
        assert spec.index_dir.parent == PROJECT_ROOT / "faiss_index_store"


def test_default_schema_modes():
    assert DATASETS["sales"].default_schema_mode == "Full schema"
    assert DATASETS["olist"].default_schema_mode == "RAG"
    assert DATASETS["wrs"].default_schema_mode == "RAG"


def test_get_secret_prefers_environment(monkeypatch):
    monkeypatch.setenv("BI_TEST_SECRET", "env-value")
    monkeypatch.setattr("streamlit.secrets", {"BI_TEST_SECRET": "secrets-value"})
    assert get_secret("BI_TEST_SECRET") == "env-value"


def test_get_secret_falls_back_to_streamlit_secrets(monkeypatch):
    monkeypatch.delenv("BI_TEST_SECRET", raising=False)
    monkeypatch.setattr("streamlit.secrets", {"BI_TEST_SECRET": "secrets-value"})
    assert get_secret("BI_TEST_SECRET") == "secrets-value"


def test_get_secret_returns_none_when_missing(monkeypatch):
    monkeypatch.delenv("BI_TEST_SECRET", raising=False)
    monkeypatch.setattr("streamlit.secrets", {})
    assert get_secret("BI_TEST_SECRET") is None


def test_setup_logger_does_not_duplicate_handlers(tmp_path):
    logger = setup_logger("test_logger", log_file=tmp_path / "app.log")
    count = len(logger.handlers)
    setup_logger("test_logger", log_file=tmp_path / "app.log")
    assert len(logger.handlers) == count
