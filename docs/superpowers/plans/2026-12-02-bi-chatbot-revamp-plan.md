# BI Chatbot Revamp Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the four legacy Streamlit entry points with one tested app built on a `bi_chatbot/` package, using GPT-6 Luna and Claude Haiku 5.5 with selectable reasoning effort, safe read-only SQL, three datasets, and a Cobalt ledger UI.

**Architecture:** A single `streamlit_app.py` composition root wires a Streamlit-free domain layer (`config`, `models`, `sql`, `database`, `schema`, `pipeline`) to thin view modules. Dataset and schema strategy are sidebar settings; SQL generation and narration are separate model calls with different effort levels. The app never writes to PostgreSQL.

**Tech Stack:** Python 3.14, Streamlit 1.52.2, LangChain 1.x (`langchain-openai`, `langchain-anthropic`, `langchain-community`, `langchain-core`, `langchain-text-splitters`), FAISS, psycopg2, pandas, pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-02-bi-chatbot-revamp-design.md`

## Global Constraints

- Single entry point: `streamlit_app.py`. No `src/` imports, no `sys.path` manipulation.
- Only two models: `gpt-6-luna` (OpenAI) and `claude-haiku-5-5` (Anthropic). No DeepSeek, Ollama, or local models.
- Effort levels exposed: `None`, `Low`, `Medium`, `High`; default `Low`.
- OpenAI mapping: `reasoning_effort` = `none|low|medium|high`.
- Anthropic mapping: `effort` = `low|medium|high`; `None` maps to `thinking={"type": "disabled"}` + `effort="low"`.
- Never pass `temperature` to either model. Use `max_tokens=8192`.
- SQL is read-only: validator + read-only transaction + 15s timeout + 500-row cap.
- Exactly one SQL repair retry on validation or database failure.
- No custom CSS or `unsafe_allow_html`; theme is `.streamlit/config.toml`.
- Domain modules (`config`, `models`, `sql`, `database`, `schema`, `pipeline`) never import Streamlit.
- Logs go to `logs/app.log`; never log secret values or the DSN.
- `src/` is removed after migration; FAISS indexes live at `faiss_index_store/` and stay gitignored.
- Work on branch `feat/bichat-revamp`. Do not merge; the owner merges.
- Stage only files created or modified by this plan. Do not stage `reference_revamp/`, `.agents/`, `skills-lock.json`, `.env`, or `logs/`.
- Verification gates: `uv run pytest`, `uv run ruff check .`, headless Streamlit boot, one real read-only Neon query.

## Review Focus

1. **Dataset switch after a follow-up** — chat history must be cleared so prior SQL is never reused against the new schema. Test in Task 8.
2. **Decimal and date values in results** — dataframe rendering and CSV export must not crash. Test in Task 7.
3. **Fenced, multi-statement, or writing SQL from a model** — unwrap fences, reject multiple statements, reject DML/DDL. Test in Task 3.
4. **First SQL attempt fails** — exactly one repair, then a clean error; no loop. Test in Task 6.
5. **Missing provider or RAG key** — Claude without `ANTHROPIC_API_KEY`, or RAG without `OPENAI_API_KEY`, degrades gracefully with no traceback. Test in Task 8.

---

### Task 1: Foundation, dataset registry, logging, and test harness

**Files:**
- Create: `bi_chatbot/__init__.py`
- Create: `bi_chatbot/config.py`
- Create: `bi_chatbot/logging_config.py`
- Create: `data/single_table/sales_database_docs.md`
- Create: `tests/conftest.py`
- Create: `tests/test_config.py`
- Modify: `pyproject.toml`
- Modify: `.gitignore`
- Move: `src/faiss_index_store/` -> `faiss_index_store/`

**Interfaces:**
- Produces: `PROJECT_ROOT`, `DATA_DIR`, `FAISS_ROOT`, `LOG_DIR`, `LLM_MAX_TOKENS=8192`, `MAX_HISTORY_MESSAGES=6`, `MAX_SQL_HISTORY_TURNS=2`, `MAX_RESULT_ROWS=500`, `STATEMENT_TIMEOUT_MS=15_000`, `DEFAULT_RETRIEVAL_K=4`, `SCHEMA_CHUNK_SIZE=3000`, `SCHEMA_CHUNK_OVERLAP=200`, `DEFAULT_DATASET_KEY="olist"`, `DEFAULT_MODEL="GPT-6 Luna"`, `DEFAULT_EFFORT="Low"`.
- Produces: `DatasetSpec`, `DATASETS: dict[str, DatasetSpec]`, `get_secret(name)`, `get_api_key(env_name)`, `setup_logger(name="bi_chatbot", log_file=None, level=logging.INFO)`, `get_logger(name=None)`.

- [ ] **Step 1: Move the FAISS index store and add dev dependencies**

```powershell
Move-Item "src\faiss_index_store" ".\faiss_index_store"
uv add --dev pytest ruff
```

Expected: `faiss_index_store/` exists at the project root; `pyproject.toml` gains a `[dependency-groups]` dev entry.

- [ ] **Step 2: Write the failing config tests**

```python
# tests/test_config.py
from pathlib import Path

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
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bi_chatbot'`.

- [ ] **Step 4: Create `bi_chatbot/config.py`**

Implement the constants and `DatasetSpec` exactly as spec section 6. Use `@dataclass(frozen=True)` with fields:

```python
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
```

Register:

- `sales` — `Sales (single table)`, prefix `sales`, 1 table, Full schema.
- `olist` — `Olist E-Commerce`, prefix `olist`, 8 tables, RAG.
- `wrs` — `WRS EHR Healthcare`, prefix `wrs`, 8 tables, RAG.

Use the schema paths from spec section 6.2. `index_dir` is `FAISS_ROOT / key`. Add six example questions and four follow-ups per dataset, drawn from the current apps and `rag_test_questions.md`.

`get_secret` reads `os.getenv` first, then lazy-imports Streamlit, catches all exceptions, and returns `None`. `get_api_key` delegates to it.

- [ ] **Step 5: Create `bi_chatbot/logging_config.py`**

`setup_logger` returns the logger unchanged when it already has handlers. Console handler at the requested level; file handler at `DEBUG` using `LOG_DIR / "app.log"` when `log_file is None`; create parent directories. `get_logger(name)` returns `logging.getLogger("bi_chatbot")` or `logging.getLogger(f"bi_chatbot.{name}")`.

- [ ] **Step 6: Create the Sales schema document**

`data/single_table/sales_database_docs.md` must include:

- Overview: one row per order line; 2003-2005 sales data.
- Table `sales.sales` with all columns from the old `SQL_GENERATION_SYSTEM_PROMPT_SINGLE_TABLE` (`ORDERNUMBER` through `DEALSIZE`), types, and descriptions.
- Notes: `SALES` is line revenue; `ORDERNUMBER` repeats across line items; count distinct order numbers for order counts; count distinct `CUSTOMERNAME` for customers; `YEAR_ID`/`MONTH_ID`/`QTR_ID` are numeric helpers; statuses include Shipped, Resolved, Cancelled, On Hold, In Process, Disputed; `DEALSIZE` is Small/Medium/Large.
- Three example queries using schema-qualified names.

- [ ] **Step 7: Create `tests/conftest.py` test doubles**

```python
import pytest
from langchain_core.messages import AIMessage


class FakeChatModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return AIMessage(content=response)


@pytest.fixture
def fake_chat_model():
    return FakeChatModel
```

Add `FakeEmbeddings(Embeddings)` with a `calls` counter and deterministic 4-dimension vectors, for Task 5.

- [ ] **Step 8: Add pytest/ruff config and caches to ignore**

```toml
[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py314"
```

Add `.pytest_cache/` and `.ruff_cache/` to `.gitignore`.

- [ ] **Step 9: Run the config tests**

Run: `uv run pytest tests/test_config.py -v`
Expected: PASS.

- [ ] **Step 10: Run ruff and commit**

Run: `uv run ruff check bi_chatbot tests/test_config.py tests/conftest.py`
Expected: no errors.

```powershell
git add bi_chatbot data/single_table/sales_database_docs.md tests pyproject.toml uv.lock .gitignore
git commit -m "feat: add bi_chatbot foundation, dataset registry, and logging"
```

---

### Task 2: Model registry and effort-aware construction

**Files:**
- Create: `bi_chatbot/models.py`
- Create: `tests/test_models.py`

**Interfaces:**
- Consumes: `LLM_MAX_TOKENS`, `get_api_key` from `bi_chatbot.config`.
- Produces: `ModelSpec`, `MODELS`, `MissingAPIKeyError`, `build_language_model(model_label: str, effort_label: str) -> BaseChatModel`.

- [ ] **Step 1: Write the failing model tests**

```python
# tests/test_models.py
import pytest

from bi_chatbot import models
from bi_chatbot.models import MODELS, MissingAPIKeyError, build_language_model


def test_registry_is_cloud_only():
    assert set(MODELS) == {"GPT-6 Luna", "Claude Haiku 5.5"}
    assert MODELS["GPT-6 Luna"].model_id == "gpt-6-luna"
    assert MODELS["Claude Haiku 5.5"].model_id == "claude-haiku-5-5"


@pytest.mark.parametrize(
    ("effort", "expected"),
    [("None", "none"), ("Low", "low"), ("Medium", "medium"), ("High", "high")],
)
def test_openai_effort_mapping(monkeypatch, effort, expected):
    captured = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(models, "ChatOpenAI", FakeChatOpenAI)
    monkeypatch.setattr(models, "get_api_key", lambda name: "test-key")

    build_language_model("GPT-6 Luna", effort)

    assert captured["model"] == "gpt-6-luna"
    assert captured["reasoning_effort"] == expected
    assert captured["max_tokens"] == 8192
    assert "temperature" not in captured


@pytest.mark.parametrize(
    ("effort", "expected_effort", "expected_thinking"),
    [
        ("None", "low", {"type": "disabled"}),
        ("Low", "low", None),
        ("Medium", "medium", None),
        ("High", "high", None),
    ],
)
def test_anthropic_effort_mapping(monkeypatch, effort, expected_effort, expected_thinking):
    captured = {}

    class FakeChatAnthropic:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(models, "ChatAnthropic", FakeChatAnthropic)
    monkeypatch.setattr(models, "get_api_key", lambda name: "test-key")

    build_language_model("Claude Haiku 5.5", effort)

    assert captured["model"] == "claude-haiku-5-5"
    assert captured["effort"] == expected_effort
    assert captured.get("thinking") == expected_thinking
    assert captured["max_tokens"] == 8192
    assert "temperature" not in captured


def test_missing_key_raises(monkeypatch):
    monkeypatch.setattr(models, "get_api_key", lambda name: None)
    with pytest.raises(MissingAPIKeyError):
        build_language_model("GPT-6 Luna", "Low")


def test_unknown_model_raises(monkeypatch):
    monkeypatch.setattr(models, "get_api_key", lambda name: "test-key")
    with pytest.raises(ValueError):
        build_language_model("Unknown", "Low")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bi_chatbot.models'`.

- [ ] **Step 3: Implement `bi_chatbot/models.py`**

Use `@dataclass(frozen=True) ModelSpec` with `label`, `provider`, `model_id`, `api_key_env`, `effort_levels=("none","low","medium","high")`, `default_effort="low"`.

`build_language_model`:

- Validate the model label and lowercase the effort.
- Raise `ValueError` for unknown models or unsupported effort.
- Raise `MissingAPIKeyError` with the env var name when the key is absent.
- OpenAI: `ChatOpenAI(model=..., api_key=..., max_tokens=LLM_MAX_TOKENS, reasoning_effort=effort)`.
- Anthropic: `ChatAnthropic(model=..., api_key=..., max_tokens=LLM_MAX_TOKENS, effort=("low" if effort == "none" else effort), thinking=({"type": "disabled"} if effort == "none" else None))`.
- Never pass `temperature`.

- [ ] **Step 4: Run the model tests**

Run: `uv run pytest tests/test_models.py -v`
Expected: PASS.

- [ ] **Step 5: Run ruff and commit**

Run: `uv run ruff check bi_chatbot/models.py tests/test_models.py`

```powershell
git add bi_chatbot/models.py tests/test_models.py
git commit -m "feat: add GPT-6 Luna and Claude Haiku 5.5 model registry with effort mapping"
```

---

### Task 3: SQL cleaning and read-only validation

**Files:**
- Create: `bi_chatbot/sql.py`
- Create: `tests/test_sql.py`

**Interfaces:**
- Produces: `UnsafeQueryError`, `clean_sql(text: str) -> str`, `validate_read_only(sql: str) -> None`.

- [ ] **Step 1: Write the failing SQL tests**

```python
# tests/test_sql.py
import pytest

from bi_chatbot.sql import UnsafeQueryError, clean_sql, validate_read_only


def test_clean_sql_unwraps_fences_and_semicolon():
    raw = "```sql\nSELECT 1;\n```"
    assert clean_sql(raw) == "SELECT 1"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "WITH x AS (SELECT 1) SELECT * FROM x",
        "SELECT 'delete from users' AS note",
        'SELECT "delete" FROM sales.sales',
        "SELECT 1 -- drop table users",
        "/* update */ SELECT 1",
        "SELECT $$insert$$ AS note",
    ],
)
def test_validate_accepts_read_only_sql(sql):
    validate_read_only(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "DELETE FROM sales.sales",
        "UPDATE sales.sales SET status = 'x'",
        "INSERT INTO sales.sales VALUES (1)",
        "DROP TABLE sales.sales",
        "ALTER TABLE sales.sales ADD COLUMN x INT",
        "CREATE TABLE x (id INT)",
        "TRUNCATE sales.sales",
        "WITH x AS (DELETE FROM sales.sales) SELECT * FROM x",
        "SELECT * INTO backup FROM sales.sales",
        "SELECT 1; SELECT 2",
    ],
)
def test_validate_rejects_unsafe_sql(sql):
    with pytest.raises(UnsafeQueryError):
        validate_read_only(sql)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_sql.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bi_chatbot.sql'`.

- [ ] **Step 3: Implement `bi_chatbot/sql.py`**

`clean_sql`:

- Strip whitespace.
- If fenced, take the first block with `re.search(r"```(?:sql)?\s*(.*?)```", text, re.S)`.
- Remove a leading `sql` line when present.
- Strip trailing semicolons and whitespace.

`validate_read_only`:

- Call `clean_sql`; reject empty.
- Mask single-quoted strings (including `''`), double-quoted identifiers, dollar-quoted strings (`$$...$$`, `$tag$...$tag$`), `--` line comments, and nested `/* ... */` comments by replacing them with spaces while preserving newlines.
- Reject any remaining `;`.
- Require the first keyword to be `SELECT` or `WITH`.
- Reject forbidden keywords with word boundaries: `insert update delete merge drop alter create truncate grant revoke copy call do vacuum analyze reindex refresh cluster lock set reset begin commit rollback savepoint release listen notify unlisten discard into`.
- Raise `UnsafeQueryError` with a short reason naming the violation.

- [ ] **Step 4: Run the SQL tests**

Run: `uv run pytest tests/test_sql.py -v`
Expected: PASS.

- [ ] **Step 5: Run ruff and commit**

Run: `uv run ruff check bi_chatbot/sql.py tests/test_sql.py`

```powershell
git add bi_chatbot/sql.py tests/test_sql.py
git commit -m "feat: add SQL cleaning and read-only validation"
```

---

### Task 4: Database connection and read-only execution

**Files:**
- Create: `bi_chatbot/database.py`
- Create: `tests/test_database.py`

**Interfaces:**
- Consumes: `MAX_RESULT_ROWS`, `STATEMENT_TIMEOUT_MS`.
- Produces: `DatabaseError`, `QueryExecutionError`, `ConnectionStatus(ok, message, latency_ms=None, server_version=None)`, `QueryResult(columns, rows, row_count, truncated, duration_ms)`, `check_connection(dsn) -> ConnectionStatus`, `execute_read_only(dsn, sql, row_limit=500, timeout_ms=15_000) -> QueryResult`.

- [ ] **Step 1: Write the failing database tests**

```python
# tests/test_database.py
import psycopg2
import pytest

from bi_chatbot import database
from bi_chatbot.database import QueryExecutionError, execute_read_only


class FakeCursor:
    def __init__(self, rows, description=(("a",), ("b",))):
        self._rows = rows
        self.description = description
        self.statements = []
        self.closed = False

    def execute(self, sql, params=None):
        self.statements.append(sql)

    def fetchmany(self, size):
        return self._rows[:size]

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.session_kwargs = None
        self.rolled_back = False
        self.closed = False

    def set_session(self, **kwargs):
        self.session_kwargs = kwargs

    def cursor(self):
        return self._cursor

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def test_execute_is_read_only_and_truncates(monkeypatch):
    cursor = FakeCursor(rows=[(1, 2), (3, 4), (5, 6)])
    connection = FakeConnection(cursor)
    monkeypatch.setattr(database.psycopg2, "connect", lambda dsn: connection)

    result = execute_read_only("postgresql://test", "SELECT 1", row_limit=2)

    assert connection.session_kwargs == {"readonly": True, "autocommit": False}
    assert cursor.statements[0] == "SET LOCAL statement_timeout = 15000"
    assert cursor.statements[1] == "SELECT 1"
    assert result.columns == ("a", "b")
    assert result.rows == ((1, 2), (3, 4))
    assert result.row_count == 2
    assert result.truncated is True
    assert connection.rolled_back and connection.closed and cursor.closed


def test_execute_wraps_database_errors(monkeypatch):
    cursor = FakeCursor(rows=[])
    connection = FakeConnection(cursor)
    monkeypatch.setattr(database.psycopg2, "connect", lambda dsn: connection)

    def boom(sql, params=None):
        raise psycopg2.OperationalError("boom")

    cursor.execute = boom

    with pytest.raises(QueryExecutionError, match="boom"):
        execute_read_only("postgresql://test", "SELECT 1")

    assert connection.rolled_back and connection.closed


def test_execute_requires_dsn():
    with pytest.raises(QueryExecutionError):
        execute_read_only(None, "SELECT 1")


def test_check_connection_reports_failure():
    status = database.check_connection(None)
    assert status.ok is False
    assert "DATABASE_URL" in status.message
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_database.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bi_chatbot.database'`.

- [ ] **Step 3: Implement `bi_chatbot/database.py`**

Implement the dataclasses and exceptions from spec section 9. `execute_read_only`:

- Raise `QueryExecutionError` when the DSN is missing.
- Open a new connection; `set_session(readonly=True, autocommit=False)`.
- Execute `f"SET LOCAL statement_timeout = {int(timeout_ms)}"` then the SQL.
- `fetchmany(row_limit + 1)`; compute `truncated`; keep `row_limit`.
- Use `cursor.description` for column names; raise when `description` is `None`.
- Measure duration with `time.perf_counter`.
- Wrap `psycopg2.Error` in `QueryExecutionError`.
- Always rollback, close cursor, and close connection in `finally`.

`check_connection`: return `ok=False` for a missing DSN; otherwise connect, measure latency, run `SELECT version()`, and return the first version string.

- [ ] **Step 4: Run the database tests**

Run: `uv run pytest tests/test_database.py -v`
Expected: PASS.

- [ ] **Step 5: Run ruff and commit**

Run: `uv run ruff check bi_chatbot/database.py tests/test_database.py`

```powershell
git add bi_chatbot/database.py tests/test_database.py
git commit -m "feat: add read-only PostgreSQL execution with timeout and row cap"
```

---

### Task 5: Schema loading, chunking, and FAISS retrieval

**Files:**
- Create: `bi_chatbot/schema.py`
- Create: `tests/test_schema.py`

**Interfaces:**
- Consumes: `DATASETS`, `DEFAULT_RETRIEVAL_K`, `SCHEMA_CHUNK_SIZE`, `SCHEMA_CHUNK_OVERLAP`, `DatasetSpec`.
- Produces: `SchemaError`, `SchemaChunk(title, content)`, `SchemaContext(text, chunks, mode)`, `load_schema(dataset)`, `split_schema(content)`, `select_schema_context(dataset, mode, question, index)`, `SchemaIndex(dataset, embeddings)` with `is_cached`, `retrieve`, `rebuild`.

- [ ] **Step 1: Write the failing schema tests**

```python
# tests/test_schema.py
import pytest

from bi_chatbot.config import DATASETS
from bi_chatbot.schema import (
    SchemaChunk,
    SchemaContext,
    SchemaError,
    SchemaIndex,
    load_schema,
    select_schema_context,
    split_schema,
)
from tests.conftest import FakeEmbeddings


def test_split_schema_keeps_small_table_intact():
    content = (
        "# Database\n\n## Table A\n\n| col | type |\n|---|---|\n| id | int |\n"
        "\n## Table B\n\n| col | type |\n|---|---|\n| id | int |\n"
    )
    chunks = split_schema(content)
    assert len(chunks) >= 2
    assert any(chunk.title == "Table A" for chunk in chunks)
    assert any("| id | int |" in chunk.content for chunk in chunks)


def test_split_schema_splits_long_sections():
    content = "# DB\n\n## Long\n\n" + ("word " * 1200)
    chunks = split_schema(content)
    assert len(chunks) > 1
    assert all(chunk.title.startswith("Long") for chunk in chunks)


def test_load_schema_missing_file_raises(tmp_path):
    spec = DATASETS["sales"]
    broken = type(spec)(
        key="broken",
        label="Broken",
        schema_prefix="broken",
        schema_path=tmp_path / "missing.md",
        index_dir=tmp_path / "index",
        table_count=1,
        description="",
        default_schema_mode="Full schema",
        example_questions=(),
        follow_up_questions=(),
    )
    with pytest.raises(SchemaError):
        load_schema(broken)


def test_select_full_schema():
    dataset = DATASETS["sales"]
    context = select_schema_context(dataset, "Full schema", "question", None)
    assert context.mode == "Full schema"
    assert context.chunks[0].title == "Full schema"
    assert dataset.schema_path.read_text(encoding="utf-8")[:20] in context.text


def test_select_rag_requires_index():
    with pytest.raises(SchemaError):
        select_schema_context(DATASETS["olist"], "RAG", "question", None)


class FakeIndex:
    def retrieve(self, query, k=4):
        return [SchemaChunk("A", "alpha"), SchemaChunk("B", "beta")]


def test_select_rag_joins_chunks():
    context = select_schema_context(DATASETS["olist"], "RAG", "question", FakeIndex())
    assert context.mode == "RAG"
    assert "alpha" in context.text and "beta" in context.text
    assert len(context.chunks) == 2


def test_schema_index_builds_and_reloads(tmp_path):
    spec = DATASETS["sales"]
    dataset = type(spec)(
        key="tiny",
        label="Tiny",
        schema_prefix="tiny",
        schema_path=tmp_path / "schema.md",
        index_dir=tmp_path / "index",
        table_count=1,
        description="",
        default_schema_mode="RAG",
        example_questions=(),
        follow_up_questions=(),
    )
    dataset.schema_path.write_text("# Tiny\n\n## Table\n\n| id | int |", encoding="utf-8")
    embeddings = FakeEmbeddings()

    index = SchemaIndex(dataset, embeddings)
    assert index.is_cached is False
    chunks = index.retrieve("id", k=1)
    assert chunks
    assert index.is_cached is True

    calls = embeddings.calls
    reopened = SchemaIndex(dataset, embeddings)
    assert embeddings.calls == calls
    assert reopened.retrieve("id", k=1)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_schema.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bi_chatbot.schema'`.

- [ ] **Step 3: Implement `bi_chatbot/schema.py`**

Implement `SchemaChunk`, `SchemaContext`, `SchemaError`, `load_schema`, and `split_schema` per spec section 8. Use `MarkdownHeaderTextSplitter` and `RecursiveCharacterTextSplitter`. Preserve table sections under `SCHEMA_CHUNK_SIZE`; suffix titles with `(1)`, `(2)` when one section produces multiple chunks.

Implement `SchemaIndex`:

- `__init__` stores dataset, embeddings, and `_store=None`, `_chunk_count=0`.
- `is_cached` checks `index_dir / "index.faiss"`.
- `_build` creates `Document`s from `split_schema`, calls `FAISS.from_documents`, saves locally, and records the chunk count.
- `retrieve` lazily loads or builds, calls `similarity_search(query, k=k)`, and returns `SchemaChunk` objects.
- `rebuild` deletes the directory, resets state, rebuilds, and returns the chunk count.

Implement `select_schema_context` per spec section 8.4.

- [ ] **Step 4: Run the schema tests**

Run: `uv run pytest tests/test_schema.py -v`
Expected: PASS.

- [ ] **Step 5: Run ruff and commit**

Run: `uv run ruff check bi_chatbot/schema.py tests/test_schema.py`

```powershell
git add bi_chatbot/schema.py tests/test_schema.py tests/conftest.py
git commit -m "feat: add schema loading, chunking, and FAISS retrieval"
```

---

### Task 6: Prompts and the query pipeline

**Files:**
- Create: `bi_chatbot/prompts.py`
- Create: `bi_chatbot/pipeline.py`
- Create: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `MAX_HISTORY_MESSAGES`, `MAX_SQL_HISTORY_TURNS`, `DatasetSpec`, `SchemaChunk`, `SchemaContext`, `select_schema_context`, `clean_sql`, `validate_read_only`, `QueryResult`, `execute_read_only`.
- Produces: `PipelineError`, `SQLGenerationError`, `PipelineResult`, `condense_question`, `generate_sql`, `narrate_answer`, `ask_database`.

- [ ] **Step 1: Write the failing pipeline tests**

```python
# tests/test_pipeline.py
import pytest

from bi_chatbot import pipeline
from bi_chatbot.config import DATASETS
from bi_chatbot.database import QueryExecutionError, QueryResult
from bi_chatbot.pipeline import SQLGenerationError, ask_database
from tests.conftest import FakeChatModel


def result(rows=((1,),), columns=("n",)):
    return QueryResult(columns, rows, len(rows), False, 12)


def test_ask_without_history_skips_condensation(monkeypatch):
    cheap = FakeChatModel(["The answer"])
    sql_model = FakeChatModel(["SELECT 1 AS n"])
    monkeypatch.setattr(pipeline, "execute_read_only", lambda dsn, sql: result())

    result_obj = ask_database(
        "How many?",
        dataset=DATASETS["sales"],
        schema_mode="Full schema",
        schema_index=None,
        sql_model=sql_model,
        cheap_model=cheap,
        dsn="postgresql://test",
    )

    assert result_obj.answer == "The answer"
    assert result_obj.sql == "SELECT 1 AS n"
    assert len(sql_model.calls) == 1
    assert len(cheap.calls) == 1


def test_ask_with_history_condenses(monkeypatch):
    cheap = FakeChatModel(["Standalone question", "The answer"])
    sql_model = FakeChatModel(["SELECT 1 AS n"])
    monkeypatch.setattr(pipeline, "execute_read_only", lambda dsn, sql: result())
    history = [{"role": "user", "content": "first"}, {"role": "assistant", "content": "answer"}]

    ask_database(
        "what about 2005?",
        dataset=DATASETS["sales"],
        schema_mode="Full schema",
        schema_index=None,
        sql_model=sql_model,
        cheap_model=cheap,
        dsn="postgresql://test",
        chat_history=history,
    )

    assert len(cheap.calls) == 2


def test_invalid_sql_triggers_one_repair(monkeypatch):
    cheap = FakeChatModel(["Answer"])
    sql_model = FakeChatModel(["DELETE FROM sales.sales", "SELECT 1 AS n"])
    monkeypatch.setattr(pipeline, "execute_read_only", lambda dsn, sql: result())

    result_obj = ask_database(
        "How many?",
        dataset=DATASETS["sales"],
        schema_mode="Full schema",
        schema_index=None,
        sql_model=sql_model,
        cheap_model=cheap,
        dsn="postgresql://test",
    )

    assert result_obj.sql == "SELECT 1 AS n"
    assert len(sql_model.calls) == 2


def test_database_error_triggers_one_repair(monkeypatch):
    cheap = FakeChatModel(["Answer"])
    sql_model = FakeChatModel(["SELECT 1 AS n", "SELECT 2 AS n"])
    attempts = {"count": 0}

    def execute(dsn, sql):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise QueryExecutionError('column "n" does not exist')
        return result()

    monkeypatch.setattr(pipeline, "execute_read_only", execute)

    result_obj = ask_database(
        "How many?",
        dataset=DATASETS["sales"],
        schema_mode="Full schema",
        schema_index=None,
        sql_model=sql_model,
        cheap_model=cheap,
        dsn="postgresql://test",
    )

    assert result_obj.sql == "SELECT 2 AS n"
    assert len(sql_model.calls) == 2


def test_two_failures_raise(monkeypatch):
    cheap = FakeChatModel([])
    sql_model = FakeChatModel(["DELETE FROM sales.sales", "DROP TABLE sales.sales"])
    monkeypatch.setattr(pipeline, "execute_read_only", lambda dsn, sql: result())

    with pytest.raises(SQLGenerationError):
        ask_database(
            "How many?",
            dataset=DATASETS["sales"],
            schema_mode="Full schema",
            schema_index=None,
            sql_model=sql_model,
            cheap_model=cheap,
            dsn="postgresql://test",
        )


def test_empty_narration_falls_back(monkeypatch):
    cheap = FakeChatModel([""])
    sql_model = FakeChatModel(["SELECT 1 AS n"])
    monkeypatch.setattr(pipeline, "execute_read_only", lambda dsn, sql: result(rows=()))

    result_obj = ask_database(
        "How many?",
        dataset=DATASETS["sales"],
        schema_mode="Full schema",
        schema_index=None,
        sql_model=sql_model,
        cheap_model=cheap,
        dsn="postgresql://test",
    )

    assert "0 row" in result_obj.answer
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bi_chatbot.pipeline'`.

- [ ] **Step 3: Create `bi_chatbot/prompts.py`**

Define:

- `build_sql_system_prompt(schema: str, schema_prefix: str) -> str` — PostgreSQL analyst rules from spec section 10.4, embedding the schema and prefix. State that only one `SELECT`/`WITH` statement is allowed, only documented columns, schema-qualified names, aliases for joins, and SQL-only output.
- `NARRATION_SYSTEM_PROMPT` — expert data analyst rules from spec section 10.6.
- `CONDENSE_INSTRUCTIONS` — rewrite a follow-up as a standalone analytics question; return only the question.

- [ ] **Step 4: Implement `bi_chatbot/pipeline.py`**

Implement:

- `PipelineError`, `SQLGenerationError`.
- `PipelineResult` frozen dataclass with the fields from spec section 10.1.
- `_response_text(response)`, `_history_messages(history)`, `_sql_history_blocks(history)`.
- `condense_question(question, history, model)` — no call without history; fall back on error.
- `generate_sql(question, schema_text, schema_prefix, history, model, feedback=None)` — system prompt, last two question/SQL blocks, question, optional feedback; clean and validate; wrap `UnsafeQueryError` in `SQLGenerationError`.
- `narrate_answer(question, sql, result, history, model)` — system prompt, recent history, question/SQL/columns/row count/truncation/markdown preview; fall back on empty output or error.
- `ask_database(question, dataset, schema_mode, schema_index, sql_model, cheap_model, dsn, chat_history=None, on_status=None)` — exact flow from spec section 10.5 with exactly one repair retry.

Status labels: `Rewriting follow-up`, `Selecting schema context`, `Writing SQL`, `Repairing SQL`, `Summarizing results`.

Log with `get_logger("pipeline")`; log SQL duration, row count, and exceptions. Do not import Streamlit.

- [ ] **Step 5: Run the pipeline tests**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: PASS.

- [ ] **Step 6: Run ruff and commit**

Run: `uv run ruff check bi_chatbot/prompts.py bi_chatbot/pipeline.py tests/test_pipeline.py`

```powershell
git add bi_chatbot/prompts.py bi_chatbot/pipeline.py tests/test_pipeline.py
git commit -m "feat: add prompt templates and SQL repair pipeline"
```

---

### Task 7: UI helpers, result rendering, and theme

**Files:**
- Create: `.streamlit/config.toml`
- Create: `bi_chatbot/ui.py`
- Create: `tests/test_ui.py`

**Interfaces:**
- Consumes: `QueryResult`.
- Produces: `ChartSpec(kind, x, y, caption)`, `result_dataframe(result)`, `chart_spec(df)`, `format_duration(ms)`, `render_result_card(message)`, `render_schema_context(chunks)`, `render_sql(sql)`.

- [ ] **Step 1: Write the failing UI tests**

```python
# tests/test_ui.py
from datetime import date
from decimal import Decimal

import pandas as pd

from bi_chatbot.database import QueryResult
from bi_chatbot.ui import chart_spec, result_dataframe


def test_result_dataframe_coerces_decimal_and_keeps_order():
    result = QueryResult(
        columns=("category", "revenue", "day"),
        rows=(("A", Decimal("10.5"), date(2024, 1, 1)),),
        row_count=1,
        truncated=False,
        duration_ms=5,
    )
    frame = result_dataframe(result)
    assert list(frame.columns) == ["category", "revenue", "day"]
    assert frame["revenue"].iloc[0] == 10.5


def test_chart_spec_bar():
    frame = pd.DataFrame({"category": ["A", "B"], "revenue": [10.0, 20.0]})
    spec = chart_spec(frame)
    assert spec is not None
    assert spec.kind == "bar"
    assert spec.x == "category"
    assert spec.y == "revenue"


def test_chart_spec_line_for_year():
    frame = pd.DataFrame({"year": [2023, 2024], "revenue": [10.0, 20.0]})
    spec = chart_spec(frame)
    assert spec is not None
    assert spec.kind == "line"
    assert spec.x == "year"


def test_chart_spec_none_for_single_numeric_column():
    assert chart_spec(pd.DataFrame({"revenue": [10.0, 20.0]})) is None
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_ui.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bi_chatbot.ui'`.

- [ ] **Step 3: Create `.streamlit/config.toml`**

Copy the Cobalt ledger theme from spec section 11.1 exactly. No custom CSS.

- [ ] **Step 4: Implement `bi_chatbot/ui.py`**

- `result_dataframe`: build a DataFrame; coerce object columns to numeric when every non-null value is numeric or `Decimal`; convert `Decimal` to float. Leave date and datetime values as temporal types so chart detection works.
- `chart_spec`: line when the first column is temporal (datetime dtype, `date`/`datetime` values, or a `year|month|quarter|date|period` name) and numeric; bar when a non-numeric dimension with 2-50 unique values and a numeric column exist; otherwise `None`. Cap chart frames at 100 rows in the renderer.
- `render_result_card(message)`: bordered container, dataframe, optional chart, CSV download. Use `width="stretch"`, `hide_index=True`, and a filename `{dataset_key}_{n}_rows.csv`.
- `render_sql(sql)`: `st.code(sql, language="sql")` inside an expander labeled `SQL` with the `:material/code:` icon.
- `render_schema_context(chunks)`: expander labeled `Schema context`; render each chunk title and a 400-character preview.

No custom HTML.

- [ ] **Step 5: Run the UI tests**

Run: `uv run pytest tests/test_ui.py -v`
Expected: PASS.

- [ ] **Step 6: Run ruff and commit**

Run: `uv run ruff check bi_chatbot/ui.py tests/test_ui.py`

```powershell
git add .streamlit/config.toml bi_chatbot/ui.py tests/test_ui.py
git commit -m "feat: add Cobalt ledger theme and result rendering helpers"
```

---

### Task 8: Views, app shell, and smoke tests

**Files:**
- Create: `bi_chatbot/views/__init__.py`
- Create: `bi_chatbot/views/setup.py`
- Create: `bi_chatbot/views/onboarding.py`
- Create: `bi_chatbot/views/chat.py`
- Create: `bi_chatbot/views/about.py`
- Create: `streamlit_app.py`
- Create: `tests/test_app_smoke.py`

**Interfaces:**
- Consumes: everything from Tasks 1-7.
- Produces: `render_setup_panel(title, message, env_lines=None)`, `render_onboarding(dataset) -> str | None`, `render_chat(dataset, schema_mode, schema_index, sql_model, cheap_model, can_chat)`, `render_about()`.

- [ ] **Step 1: Write the failing app smoke tests**

```python
# tests/test_app_smoke.py
from pathlib import Path

from streamlit.testing.v1 import AppTest

from bi_chatbot.database import ConnectionStatus

APP_PATH = Path(__file__).resolve().parents[1] / "streamlit_app.py"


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
    assert app.pills


def test_app_without_database_url_shows_setup(monkeypatch):
    configured_env(monkeypatch)
    monkeypatch.setattr("bi_chatbot.config.get_secret", lambda name: None if name == "DATABASE_URL" else "test-key")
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_app_smoke.py -v`
Expected: FAIL because `streamlit_app.py` does not exist.

- [ ] **Step 3: Create the view modules**

`views/setup.py`: render an error title/message, optional `st.code` block with env lines, and a caption that secrets can live in `.env` or Streamlit secrets. No traceback.

`views/onboarding.py`: dataset card from spec section 11.5; return the selected suggestion. Use `st.pills`, badges for prefix/table count/default mode, an examples expander, and a "How it works" expander with the five steps.

`views/about.py`: model card, workflow, privacy, limitations, author links from spec section 11.8.

`views/chat.py`:

- `render_chat(...)` renders history, then onboarding (if no messages), then `st.chat_input`.
- `_process_prompt(...)` appends the user message, renders it, opens `st.chat_message("assistant")` + `st.status`, calls `ask_database` with `chat_history=messages[:-1]`, renders the answer/result/SQL/schema, appends the assistant message with `answer`, `sql`, `columns`, `rows`, `row_count`, `truncated`, `duration_ms`, `schema_mode`, `schema_chunks`, `dataset_key`, and `model_label`.
- On `PipelineError`, `SchemaError`, `DatabaseError`, or unexpected exception: log, mark the status error, show `st.error`, keep the user message, append no assistant message.
- Disable `st.chat_input` when `can_chat` is false and show a caption explaining why.
- No `st.rerun()` after answering.

- [ ] **Step 4: Create `streamlit_app.py`**

Implement the composition root from spec section 11.2:

- Import domain modules as modules (`import bi_chatbot.config as config`, `import bi_chatbot.database as database`, `import bi_chatbot.models as models`, `import bi_chatbot.schema as schema`) so tests can monkeypatch their functions.
- `load_dotenv()`, `setup_logger()`, `st.set_page_config(page_title="BI Chatbot", page_icon=":material/query_stats:", layout="wide")`.
- `init_session_state()`.
- Cached functions:
  - `@st.cache_data(ttl="60s") get_connection_status(dsn)` calling `database.check_connection`.
  - `@st.cache_resource get_embeddings()` using `OpenAIEmbeddings(model="text-embedding-3-large", api_key=...)`.
  - `@st.cache_resource get_schema_index(dataset_key)` building `SchemaIndex`.
  - `@st.cache_resource get_language_model(model_label, effort_label)` calling `models.build_language_model`.
- Sidebar:
  - Dataset selectbox with `key="dataset"`; on change clear messages, reset schema mode, update `active_dataset`, rerun.
  - Schema-mode segmented control; force Full schema when the OpenAI key is missing.
  - Model selectbox; if the selected key is missing, show an error and set `can_chat=False`.
  - Effort segmented control.
  - Connection status, `Test connection` button clearing the cache, `Clear chat`, About expander.
- Header title/caption/badges.
- Setup routing: missing `DATABASE_URL` or failed connection -> setup panel and stop.
- Build `schema_index` only in RAG mode with an OpenAI key.
- Render onboarding + chat.

- [ ] **Step 5: Run the smoke tests**

Run: `uv run pytest tests/test_app_smoke.py -v`
Expected: PASS.

- [ ] **Step 6: Run the full suite and ruff**

Run: `uv run pytest -v`
Run: `uv run ruff check .`
Expected: PASS and no errors in new code (legacy `src/` may still report until Task 9).

- [ ] **Step 7: Manual UI boot**

Run: `uv run streamlit run streamlit_app.py --server.headless true --server.port 8501`
Expected: startup without traceback; `http://localhost:8501/_stcore/health` returns `ok`. Stop the process.

- [ ] **Step 8: Commit**

```powershell
git add bi_chatbot/views streamlit_app.py tests/test_app_smoke.py
git commit -m "feat: add BI Chatbot views, app shell, and smoke tests"
```

---

### Task 9: Seed script, legacy cleanup, docs, and final gates

**Files:**
- Create: `scripts/seed_database.py`
- Delete: `src/` (entire tree)
- Modify: `.env.example`
- Modify: `requirements.txt`
- Modify: `pyproject.toml`
- Modify: `README.md`

**Interfaces:**
- Consumes: `DATASETS`, `PROJECT_ROOT`, `get_secret`.
- Produces: runnable `python scripts/seed_database.py --dataset sales|olist|wrs|all [--recreate]`.

- [ ] **Step 1: Create `scripts/seed_database.py`**

Use `argparse` with `--dataset` choices `sales`, `olist`, `wrs`, `all`, and `--recreate`. For each selected dataset:

- Load CSVs from `DATASETS[key].schema_path.parent`.
- Map pandas dtypes to `INT`, `FLOAT`, `BOOLEAN`, `TIMESTAMP`, or `VARCHAR(255)`.
- Create the schema; drop tables only when `--recreate` is set.
- Batch insert with `psycopg2.extras.execute_values`, `page_size=10000`.
- Print per-table row counts.
- Exit non-zero with a readable message on connection or SQL failure.

For Sales, read `sales_data_sample.csv` with `encoding="ISO-8859-1"`. For Olist, read all 8 CSV names from the old script; drop the index column from `product_dataset.csv`. For WRS, read all 8 CSV names.

- [ ] **Step 2: Delete the legacy `src/` tree**

```powershell
Remove-Item -Recurse -Force "src"
```

Expected: `src/` no longer exists; no app imports reference it.

- [ ] **Step 3: Update `.env.example`**

```env
# Neon Postgres connection string (pooler endpoint)
DATABASE_URL=postgresql://user:password@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require

# Model credentials
OPENAI_API_KEY=your_openai_api_key
ANTHROPIC_API_KEY=your_anthropic_api_key
```

Remove obsolete keys and comments.

- [ ] **Step 4: Update `pyproject.toml` and `requirements.txt`**

Runtime dependencies: `faiss-cpu`, `langchain-anthropic`, `langchain-community`, `langchain-core`, `langchain-openai`, `langchain-text-splitters`, `pandas`, `psycopg2-binary`, `python-dotenv`, `streamlit`. Remove direct `langchain`, `numpy`, `openai`, and `anthropic` declarations (they remain transitive). Keep the dev group and tool config.

Run:

```powershell
uv lock
uv sync
```

Expected: `uv.lock` updates, environment syncs, imports still work.

- [ ] **Step 5: Rewrite `README.md`**

Cover:

- Title and one-paragraph overview.
- Screenshot/header image reference only if the asset still matches; remove stale screenshots.
- Features: three datasets, RAG/full-schema modes, follow-up memory, SQL repair, read-only execution, result table/chart/CSV, model/effort selection.
- Architecture tree matching the new package.
- Quick start: `uv sync`, `.env`, `uv run streamlit run streamlit_app.py`.
- Database seeding: `uv run python scripts/seed_database.py --dataset all`.
- Models: GPT-6 Luna and Claude Haiku 5.5; effort levels and default; narration uses None.
- Safety: read-only, timeout, row cap.
- Tests: `uv run pytest`, `uv run ruff check .`.
- Limitations: LLM SQL can be wrong; no writes; charts are simple raw-row views.
- Remove all GPT-4.1 mini, Claude Haiku 4.5, four-app-variant, and obsolete `datasets/` references.

- [ ] **Step 6: Verify no legacy references remain**

```powershell
rg -n "from src|import src|sys\.path\.(append|insert)" --glob '!docs/**' --glob '!reference_revamp/**' --glob '!faiss_index_store/**'
rg -ni "gpt-4\.1|claude-haiku-4-5|MODEL_OPTIONS|SHOW_DEBUG_INFO|unsafe_allow_html|deepseek|ollama" --glob '!docs/**' --glob '!reference_revamp/**' --glob '!faiss_index_store/**'
rg -n "st\.(error|success|warning|toast|spinner)" bi_chatbot/config.py bi_chatbot/models.py bi_chatbot/sql.py bi_chatbot/database.py bi_chatbot/schema.py bi_chatbot/pipeline.py
```

Expected: no matches in application code or README.

- [ ] **Step 7: Run the full verification gates**

```powershell
uv run pytest -v
uv run ruff check .
```

Expected: all tests pass; ruff reports no errors.

- [ ] **Step 8: Run a real read-only query against Neon**

Use the app's domain functions in a one-off command:

```powershell
uv run python -c "from dotenv import load_dotenv; load_dotenv(); from bi_chatbot.config import get_secret; from bi_chatbot.database import execute_read_only; r = execute_read_only(get_secret('DATABASE_URL'), 'SELECT 1 AS ok'); print(r.columns, r.rows, r.row_count, r.truncated)"
```

Expected: `('ok',) ((1,),) 1 False` (values may differ; no traceback).

- [ ] **Step 9: Headless Streamlit boot**

```powershell
uv run streamlit run streamlit_app.py --server.headless true --server.port 8501
```

Expected: health endpoint returns `ok`; no traceback in the log. Stop the process.

- [ ] **Step 10: Final repository check and commit**

```powershell
git status --short
git add scripts .streamlit bi_chatbot streamlit_app.py tests pyproject.toml uv.lock requirements.txt README.md .env.example .gitignore data/single_table/sales_database_docs.md docs/superpowers
git commit -m "chore: remove legacy app, add seed script, and refresh docs"
```

Confirm staged files exclude `.env`, `.agents/`, `skills-lock.json`, `reference_revamp/`, `logs/`, and `faiss_index_store/`.

- [ ] **Step 11: Push the branch**

```powershell
git push -u origin feat/bichat-revamp
```

Expected: branch published. Do not open or merge a pull request; the owner merges.

---

## Plan Self-Review

- **Spec coverage:** Foundation (Task 1), models (Task 2), SQL safety (Task 3), database (Task 4), schema RAG (Task 5), pipeline (Task 6), UI/theme (Task 7), app shell/views (Task 8), cleanup/docs/gates (Task 9).
- **Step scan:** Each step names a file, signature, command, or test assertion. No TBD or "handle edge cases" steps.
- **Type consistency:** `DatasetSpec`, `SchemaChunk`, `SchemaContext`, `QueryResult`, `ConnectionStatus`, `PipelineResult`, and `ChartSpec` are defined once and reused with the same field names.
- **Review Focus:** Dataset switching (Task 8), Decimal/date rendering (Task 7), unsafe SQL (Task 3), one-repair limit (Task 6), missing keys (Task 8).
- **Proportion:** The plan carries interfaces and assertions; implementation bodies are left to the engineer.
