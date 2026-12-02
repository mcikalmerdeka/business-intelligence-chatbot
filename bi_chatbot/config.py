"""Application paths, dataset registry, constants, and secret lookup."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
FAISS_ROOT = PROJECT_ROOT / "faiss_index_store"
LOG_DIR = PROJECT_ROOT / "logs"

LLM_MAX_TOKENS = 8192
MAX_HISTORY_MESSAGES = 6
MAX_SQL_HISTORY_TURNS = 2
MAX_RESULT_ROWS = 500
STATEMENT_TIMEOUT_MS = 15_000
CONNECT_TIMEOUT_SECONDS = 10
DEFAULT_RETRIEVAL_K = 4
SCHEMA_CHUNK_SIZE = 3000
SCHEMA_CHUNK_OVERLAP = 200

DEFAULT_DATASET_KEY = "olist"
DEFAULT_MODEL = "GPT-6 Luna"
DEFAULT_EFFORT = "Low"


@dataclass(frozen=True)
class DatasetSpec:
    """Everything the app needs to know about one queryable dataset."""

    key: str
    label: str
    schema_prefix: str
    schema_path: Path
    index_dir: Path
    table_count: int
    description: str
    default_schema_mode: Literal["RAG", "Full schema"]
    example_questions: tuple[str, ...]
    follow_up_questions: tuple[str, ...]


DATASETS: dict[str, DatasetSpec] = {
    "sales": DatasetSpec(
        key="sales",
        label="Sales (single table)",
        schema_prefix="sales",
        schema_path=DATA_DIR / "single_table" / "sales_database_docs.md",
        index_dir=FAISS_ROOT / "sales",
        table_count=1,
        description=(
            "Order-line sales data from 2003-2005. One table is small enough "
            "to send whole, so full schema is the default."
        ),
        default_schema_mode="Full schema",
        example_questions=(
            "What were the total sales in 2003 and 2004?",
            "Show me the top 5 customers by revenue.",
            "Which product line has the highest average order value?",
            "What is the total revenue by country?",
            "How many orders were placed in each quarter of 2004?",
            "What is the distribution of deal sizes?",
        ),
        follow_up_questions=(
            "What about for 2005?",
            "Which of them had the highest growth?",
            "Break that down by product line.",
            "Show me the same for the top 3 countries.",
        ),
    ),
    "olist": DatasetSpec(
        key="olist",
        label="Olist E-Commerce",
        schema_prefix="olist",
        schema_path=DATA_DIR / "multiple_tables" / "olist_db" / "olist_database_docs.md",
        index_dir=FAISS_ROOT / "olist",
        table_count=8,
        description=(
            "Brazilian e-commerce orders from 2016-2018 across eight related "
            "tables. RAG retrieves the table definitions a question needs."
        ),
        default_schema_mode="RAG",
        example_questions=(
            "What is the average monthly active user count for each year?",
            "How many customers made more than one purchase for each year?",
            "What are the top product categories by total revenue?",
            "What is the average order value by payment type?",
            "Which states generate the most revenue?",
            "Which sellers have the highest number of orders?",
        ),
        follow_up_questions=(
            "Which one showed the most significant increase?",
            "Break down those results by customer location.",
            "Show me the same trend for the top 5 categories.",
            "What was the year-over-year growth rate?",
        ),
    ),
    "wrs": DatasetSpec(
        key="wrs",
        label="WRS EHR Healthcare",
        schema_prefix="wrs",
        schema_path=DATA_DIR / "multiple_tables" / "wrs_ehr_db" / "ehr_database_docs.md",
        index_dir=FAISS_ROOT / "wrs",
        table_count=8,
        description=(
            "Synthetic electronic health records covering patients, providers, "
            "appointments, diagnoses, prescriptions, and lab results."
        ),
        default_schema_mode="RAG",
        example_questions=(
            "How many patients were diagnosed with diabetes in 2024?",
            "What are the most common diagnoses across all facilities?",
            "Which providers have the highest patient appointment counts?",
            "Show me the top 10 most prescribed medications.",
            "What percentage of lab results came back abnormal?",
            "What insurance plans are most frequently used by patients?",
        ),
        follow_up_questions=(
            "Which of them had the highest count?",
            "Break that down by facility type.",
            "Show me the same for active patients only.",
            "What was the trend over the past 12 months?",
        ),
    ),
}


def get_secret(name: str) -> str | None:
    """Read a secret from the environment, then Streamlit secrets.

    Environment variables win so local ``.env`` files keep working. The
    Streamlit fallback supports hosted deployments. Values are never logged.
    """
    value = os.getenv(name)
    if value:
        return value

    try:
        import streamlit as st

        secrets = st.secrets
        if hasattr(secrets, "get"):
            secret = secrets.get(name)
        else:
            secret = secrets[name]
        if secret:
            return str(secret)
    except Exception:  # noqa: BLE001 - Streamlit raises several secret-file errors
        return None

    return None


def get_api_key(env_name: str) -> str | None:
    """Return a provider API key without caching it at import time."""
    return get_secret(env_name)
