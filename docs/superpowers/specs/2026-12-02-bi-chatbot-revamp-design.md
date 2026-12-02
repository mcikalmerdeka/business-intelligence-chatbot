# BI Chatbot Revamp - Design Spec

- **Date:** 2026-12-02
- **Status:** Approved in conversation; implementation plan pending
- **Scope:** Full application revamp: architecture, workflow, SQL safety, UI, models, tests, and dead-code removal
- **Reference:** `reference_revamp/` (engineering and UI patterns, not a visual clone)
- **Skills applied:** `developing-with-streamlit` (chat UI, design, layouts, performance, session state, themes, selection widgets, code organization)

---

## 1. Context

The repository is a Streamlit "chat with your PostgreSQL database" app. It converts natural-language questions into SQL, executes the SQL against a Neon Postgres database, and asks a second LLM call to narrate the result.

The current implementation has four divergent entry points:

- `src/app_single_basic.py`
- `src/app_single_rag.py`
- `src/app_multi_basic.py`
- `src/app_multi_rag.py`

They duplicate the same workflow and differ only in dataset scope and schema retrieval. The repository also contains stale code and configuration:

- `src/config/settings.py` points schema paths at `datasets/...`, but the data lives under `data/...`; schema loading is broken.
- `src/core/llm_client.py` uses the raw OpenAI and Anthropic SDKs, ignores the value side of `MODEL_OPTIONS`, passes `max_tokens=4000`, and has no reasoning-effort control.
- `src/core/database.py` and `src/core/rag.py` call `st.error()` from the domain layer, mixing UI and logic.
- The FAISS index store lives under `src/faiss_index_store/` instead of the project root.
- The setup scripts under `src/utils/` also reference the obsolete `datasets/` paths.
- A fixed footer is injected with custom CSS and `unsafe_allow_html`.
- Debug output is always on (`SHOW_DEBUG_INFO = True`) and prints raw result rows.
- The README documents GPT-4.1 mini, Claude Haiku 4.5, four app variants, and paths that no longer exist.

The reference project demonstrates the desired engineering shape: one `streamlit_app.py` composition root, a focused package, thin view modules, native `config.toml` theming, a model registry with effort mapping, and tests.

---

## 2. Goals

1. Replace the four entry points with one app: `streamlit_app.py`.
2. Rebuild the project around a `bi_chatbot/` package with clear domain boundaries.
3. Preserve the real product: natural language -> SQL -> results -> narrative answer across three datasets, with follow-up memory.
4. Keep both schema strategies behind a single **Schema context** control: RAG retrieval or the full schema document.
5. Modernize the UI with Streamlit-native patterns: `config.toml` theme, Material icons, badges, bordered containers, forms, `st.status`, `st.toast`, `st.pills`, `st.segmented_control`, `st.chat_message`, `st.chat_input`.
6. Replace the models with **GPT-6 Luna** and **Claude Haiku 5.5**, with selectable reasoning effort (default **Low**).
7. Make SQL execution safe: read-only, timeout-bound, row-capped, and validated before execution.
8. Improve answer reliability with a one-shot SQL repair loop that feeds validation or database errors back to the model.
9. Remove dead code, unused imports, stale UI copy, and duplicate entry points.
10. Add a focused test suite and an `AppTest` smoke test.
11. Rewrite the README and `.env.example` to match the new architecture.

---

## 3. Non-goals

- Write operations, DDL, migrations, or database administration from the chat UI.
- Authentication, multi-tenancy, billing, or per-user query history.
- Streaming token-by-token responses. `st.status` provides progress; streaming is future work.
- A semantic layer, dbt models, or metric definitions.
- Chart authoring beyond a deterministic auto-chart for simple result shapes.
- Supporting arbitrary database dialects. PostgreSQL only.
- Keeping the four legacy apps as compatibility shims.

---

## 4. Decisions

| # | Decision | Choice |
|---|---|---|
| 1 | Entry point | One `streamlit_app.py` |
| 2 | Package | `bi_chatbot/` with `views/` |
| 3 | Datasets | Sales (single table), Olist E-Commerce, WRS EHR |
| 4 | Schema strategy | Sidebar segmented control: `RAG` / `Full schema` |
| 5 | Default dataset | Olist E-Commerce |
| 6 | Default schema mode | Full schema for Sales; RAG for Olist and WRS |
| 7 | Models | GPT-6 Luna and Claude Haiku 5.5 |
| 8 | Effort | `None`, `Low`, `Medium`, `High`; default `Low` |
| 9 | Effort allocation | Selected effort for SQL generation; `None` for condensation and narration |
| 10 | SQL safety | Read-only transaction, 15s timeout, 500-row cap, validator |
| 11 | SQL repair | One retry on validation or database error |
| 12 | Results UI | Dataframe + auto-chart + SQL expander + CSV download |
| 13 | Theme | Cobalt ledger, native `config.toml`, light + dark |
| 14 | Tests | Unit suite + `AppTest` smoke tests |
| 15 | Setup scripts | One `scripts/seed_database.py` CLI |

---

## 5. Target architecture

```
streamlit_app.py                  # single entry: page config, state, sidebar, routing
.streamlit/
  config.toml                     # Cobalt ledger light/dark theme
bi_chatbot/
  __init__.py
  config.py                       # paths, DatasetSpec registry, constants, secret lookup
  logging_config.py               # one logger, console + logs/app.log
  models.py                       # ModelSpec, registry, build_language_model
  prompts.py                      # SQL generation, narration, condensation prompts
  schema.py                       # schema loading, markdown-aware chunking, FAISS index
  database.py                     # connection check, read-only execution, QueryResult
  sql.py                          # clean_sql, validate_read_only, UnsafeQueryError
  pipeline.py                     # condense -> schema -> SQL -> execute -> narrate
  ui.py                           # formatting, badges, result card, chart rules
  views/
    __init__.py
    setup.py                      # missing-key / database-unreachable panels
    onboarding.py                 # dataset overview, suggestions, how it works
    chat.py                       # history, input, status, errors
    about.py                      # model card, workflow, privacy, limitations
scripts/
  seed_database.py                # sales/olist/wrs seeding with argparse
tests/
  conftest.py
  test_config.py
  test_models.py
  test_sql.py
  test_schema.py
  test_database.py
  test_pipeline.py
  test_ui.py
  test_app_smoke.py
docs/
  superpowers/
    specs/2026-12-02-bi-chatbot-revamp-design.md
    plans/2026-12-02-bi-chatbot-revamp-plan.md
```

`src/` is removed after migration. Imports are absolute from the project root; no `sys.path` manipulation.

The FAISS index store moves from `src/faiss_index_store/` to `faiss_index_store/`. It remains gitignored; indexes are reused locally and rebuilt on first use when absent.

---

## 6. Configuration and datasets

### 6.1 Constants (`bi_chatbot/config.py`)

```python
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
FAISS_ROOT = PROJECT_ROOT / "faiss_index_store"
LOG_DIR = PROJECT_ROOT / "logs"

LLM_MAX_TOKENS = 8192
MAX_HISTORY_MESSAGES = 6
MAX_SQL_HISTORY_TURNS = 2
MAX_RESULT_ROWS = 500
STATEMENT_TIMEOUT_MS = 15_000
DEFAULT_RETRIEVAL_K = 4

DEFAULT_DATASET_KEY = "olist"
DEFAULT_MODEL = "GPT-6 Luna"
DEFAULT_EFFORT = "Low"
```

### 6.2 Dataset registry

```python
@dataclass(frozen=True)
class DatasetSpec:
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

| Key | Label | Prefix | Schema doc | Index | Default mode |
|---|---|---|---|---|---|
| `sales` | Sales (single table) | `sales` | `data/single_table/sales_database_docs.md` | `faiss_index_store/sales` | Full schema |
| `olist` | Olist E-Commerce | `olist` | `data/multiple_tables/olist_db/olist_database_docs.md` | `faiss_index_store/olist` | RAG |
| `wrs` | WRS EHR Healthcare | `wrs` | `data/multiple_tables/wrs_ehr_db/ehr_database_docs.md` | `faiss_index_store/wrs` | RAG |

Each dataset carries six curated example questions and four follow-up examples. The Sales schema doc is new; it is derived from the existing `SQL_GENERATION_SYSTEM_PROMPT_SINGLE_TABLE` column list and adds table notes, date coverage, and query cautions.

### 6.3 Secrets

`get_secret(name: str) -> str | None`:

1. `os.getenv(name)`.
2. Lazy `import streamlit as st`; try `st.secrets.get(name)` or `st.secrets[name]`.
3. Catch missing-secret and parse errors; return `None`.
4. Never log the value.

`get_api_key(env_name: str)` is a thin alias.

`.env` keys:

```
DATABASE_URL=postgresql://...
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
```

No Tavily key is needed. No DeepSeek or Ollama keys.

### 6.4 Session state

```python
st.session_state.setdefault("messages", [])
st.session_state.setdefault("dataset", DEFAULT_DATASET_KEY)
st.session_state.setdefault("active_dataset", DEFAULT_DATASET_KEY)
st.session_state.setdefault("schema_mode", DATASETS[DEFAULT_DATASET_KEY].default_schema_mode)
st.session_state.setdefault("model_choice", DEFAULT_MODEL)
st.session_state.setdefault("effort", DEFAULT_EFFORT)
```

Widgets use `key=` only; defaults live in session state. On dataset change: clear `messages`, reset `schema_mode` to the new dataset's default, update `active_dataset`, and `st.rerun()`.

---

## 7. Models and effort

### 7.1 Registry (`bi_chatbot/models.py`)

```python
@dataclass(frozen=True)
class ModelSpec:
    label: str
    provider: Literal["openai", "anthropic"]
    model_id: str
    api_key_env: str
    effort_levels: tuple[str, ...] = ("none", "low", "medium", "high")
    default_effort: str = "low"

MODELS = {
    "GPT-6 Luna": ModelSpec(
        label="GPT-6 Luna",
        provider="openai",
        model_id="gpt-6-luna",
        api_key_env="OPENAI_API_KEY",
    ),
    "Claude Haiku 5.5": ModelSpec(
        label="Claude Haiku 5.5",
        provider="anthropic",
        model_id="claude-haiku-5-5",
        api_key_env="ANTHROPIC_API_KEY",
    ),
}
```

Verified current model facts (December 2026):

- **GPT-6 Luna** - model ID `gpt-6-luna`; `reasoning.effort` supports `none`, `low`, `medium`, `high`, `xhigh`, `max`; text and image input; 1.05M context.
- **Claude Haiku 5.5** - model ID `claude-haiku-5-5`; adaptive thinking steered by `effort`; omit `temperature`, `top_p`, `top_k`; adaptive thinking is on by default; `thinking={"type":"disabled"}` is accepted at `high` effort or below.

### 7.2 Effort mapping

UI labels: `None`, `Low`, `Medium`, `High`. Default: `Low`.

| UI | GPT-6 Luna | Claude Haiku 5.5 |
|---|---|---|
| None | `reasoning_effort="none"` | `thinking={"type": "disabled"}`, `effort="low"` |
| Low | `reasoning_effort="low"` | `effort="low"` |
| Medium | `reasoning_effort="medium"` | `effort="medium"` |
| High | `reasoning_effort="high"` | `effort="high"` |

Construction rules:

- Do **not** pass `temperature` to either model.
- `max_tokens=8192` because reasoning tokens count toward the limit.
- `build_language_model(model_label, effort_label)` raises `MissingAPIKeyError` when the provider key is absent.
- `streamlit_app.py` wraps it in `@st.cache_resource get_language_model(model_label, effort_label)`.
- SQL generation uses the selected effort.
- Condensation and narration use the same model at effort `None` (`get_language_model(model_label, "None")`), cached separately.
- `xhigh` and `max` exist in the API but are not exposed in v1.

---

## 8. Schema layer

### 8.1 Loading

`load_schema(spec: DatasetSpec) -> str` reads the schema markdown. Raise `SchemaError` with the path when the file is missing or empty.

### 8.2 Chunking

`split_schema(content: str) -> list[SchemaChunk]`:

1. Use `MarkdownHeaderTextSplitter` with `#`, `##`, and `###` headings.
2. Further split only sections longer than `SCHEMA_CHUNK_SIZE` (3000 chars) with `RecursiveCharacterTextSplitter` using separators `["\n\n", "\n", ". ", " "]` and overlap 200.
3. Keep each markdown table intact whenever it fits within the size limit.
4. `SchemaChunk` carries `title` (the nearest heading, or `Schema section N`) and `content`.

`SCHEMA_CHUNK_SIZE = 3000`, `SCHEMA_CHUNK_OVERLAP = 200`.

### 8.3 Index

`SchemaIndex`:

```python
class SchemaIndex:
    def __init__(self, spec: DatasetSpec, embeddings: Embeddings) -> None: ...
    @property
    def is_cached(self) -> bool: ...
    def retrieve(self, query: str, k: int = DEFAULT_RETRIEVAL_K) -> list[SchemaChunk]: ...
    def rebuild(self) -> int: ...
```

- Uses `langchain_community.vectorstores.FAISS`.
- `retrieve` loads from `spec.index_dir` on first call if present; otherwise splits the schema, builds, and saves the index.
- `rebuild` deletes the stored index, rebuilds, saves, and returns the chunk count.
- Loading uses `allow_dangerous_deserialization=True` because the index is produced locally by this app.
- The embeddings object is `OpenAIEmbeddings(model="text-embedding-3-large")`, created once in `streamlit_app.py` with `@st.cache_resource`.
- `SchemaIndex` is cached per dataset key with `@st.cache_resource` in `streamlit_app.py`.
- RAG requires `OPENAI_API_KEY`. If it is absent, the sidebar forces `Full schema` and explains why.

### 8.4 Selection

```python
@dataclass(frozen=True)
class SchemaContext:
    text: str
    chunks: tuple[SchemaChunk, ...]
    mode: str

def select_schema_context(
    dataset: DatasetSpec,
    mode: str,
    question: str,
    index: SchemaIndex | None,
) -> SchemaContext: ...
```

- `Full schema`: returns the entire document as one chunk titled `Full schema`.
- `RAG`: raises `SchemaError` when `index` is `None`; otherwise retrieves `DEFAULT_RETRIEVAL_K` chunks, joins them with `\n\n---\n\n`, and preserves chunk metadata for the UI.

---

## 9. Database and SQL safety

### 9.1 Connection check

```python
@dataclass(frozen=True)
class ConnectionStatus:
    ok: bool
    message: str
    latency_ms: int | None = None
    server_version: str | None = None

def check_connection(dsn: str | None) -> ConnectionStatus: ...
```

- Returns `ok=False` with a readable message when the DSN is missing or the connection fails.
- Runs `SELECT version()` and measures latency.
- No Streamlit imports.
- Cached in `streamlit_app.py` with `@st.cache_data(ttl="60s")`.

### 9.2 Read-only execution

```python
@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    rows: tuple[tuple, ...]
    row_count: int
    truncated: bool
    duration_ms: int

def execute_read_only(
    dsn: str,
    sql: str,
    row_limit: int = MAX_RESULT_ROWS,
    timeout_ms: int = STATEMENT_TIMEOUT_MS,
) -> QueryResult: ...
```

Rules:

1. Open a new `psycopg2` connection per query.
2. `conn.set_session(readonly=True, autocommit=False)`.
3. Execute `SET LOCAL statement_timeout = <int>` with an internal integer, never user input.
4. Execute the validated SQL.
5. `cursor.fetchmany(row_limit + 1)`; `truncated = len(rows) > row_limit`; keep the first `row_limit`.
6. Read column names from `cursor.description`.
7. Always `rollback()` and `close()` in `finally`.
8. Wrap `psycopg2` errors in `QueryExecutionError` with the database message.

This is defense in depth: the validator blocks writes before execution, and the read-only transaction blocks them at the database as well.

### 9.3 SQL cleaning and validation (`bi_chatbot/sql.py`)

`clean_sql(text)`:

- Extract the contents of the first fenced code block when present.
- Remove a leading `sql` language label.
- Strip leading and trailing whitespace and trailing semicolons.

`validate_read_only(sql)` raises `UnsafeQueryError` when:

- The SQL is empty.
- More than one statement is present (any `;` remains after masking literals and comments).
- The first keyword is not `SELECT` or `WITH`.
- A forbidden keyword appears outside string literals, quoted identifiers, and comments: `insert`, `update`, `delete`, `merge`, `drop`, `alter`, `create`, `truncate`, `grant`, `revoke`, `copy`, `call`, `do`, `vacuum`, `analyze`, `reindex`, `refresh`, `cluster`, `lock`, `set`, `reset`, `begin`, `commit`, `rollback`, `savepoint`, `release`, `listen`, `notify`, `unlisten`, `discard`, `into`.
- `SELECT ... INTO` is therefore rejected.

Masking:

- Single-quoted strings, including doubled `''` escapes.
- PostgreSQL escape strings (`E'...'` / `e'...'`) with backslash escapes, and Unicode escape strings (`U&'...'`).
- Double-quoted identifiers.
- Dollar-quoted strings (`$$...$$`, `$tag$...$tag$`).
- `--` line comments and `/* ... */` block comments.

The validator is deliberately conservative. A false positive is acceptable; the repair loop gives the model a chance to produce simpler SQL.

---

## 10. Pipeline

### 10.1 Data structures

```python
@dataclass(frozen=True)
class PipelineResult:
    answer: str
    sql: str
    columns: tuple[str, ...]
    rows: tuple[tuple, ...]
    row_count: int
    truncated: bool
    duration_ms: int
    standalone_question: str
    schema_mode: str
    schema_chunks: tuple[SchemaChunk, ...]
```

Custom exceptions:

- `PipelineError`
- `SQLGenerationError(PipelineError)`

### 10.2 History

- `MAX_HISTORY_MESSAGES = 6` textual messages for condensation and narration.
- `MAX_SQL_HISTORY_TURNS = 2` prior question/SQL pairs for SQL generation.
- `_history_messages(history)` converts user/assistant dicts to `HumanMessage`/`AIMessage`.
- `_sql_history_blocks(history)` extracts the last two turns where the assistant message has a `sql` field; each block includes the preceding user question and the SQL.

### 10.3 Condensation

`condense_question(question, history, model) -> str`:

- Return the question unchanged when history is empty; no model call.
- Otherwise send the last `MAX_HISTORY_MESSAGES` messages plus the condensation prompt.
- Return the rewritten standalone question.
- On failure, log and return the original question.

### 10.4 SQL generation

`generate_sql(question, schema_text, schema_prefix, history, model, feedback=None) -> str`:

- System message: senior PostgreSQL analyst rules, schema documentation, schema prefix, output contract.
- History: last two question/SQL blocks.
- User message: the standalone question and, when repairing, the previous failure.
- Invoke the model, extract text, `clean_sql`, and `validate_read_only`.
- Raise `SQLGenerationError` with a readable reason when the response is empty or invalid. The repair loop treats this exactly like a database error.

Prompt rules:

- PostgreSQL only.
- Use `schema_prefix.table_name` on every table reference.
- Use only documented columns.
- One `SELECT` or `WITH` statement.
- No DML, DDL, or comments that obscure the statement.
- Alias joined tables and qualify ambiguous columns.
- Add `ORDER BY` for rankings.
- Return SQL only; no fences, no prose.
- Prefer explicit casts for dates and numeric comparisons.

### 10.5 Execution and repair

`ask_database(...)`:

1. Status `"Rewriting follow-up"` when history exists; condense.
2. Status `"Selecting schema context"`; `select_schema_context`.
3. Status `"Writing SQL"`.
4. Attempt 1: `generate_sql`, then `execute_read_only`.
5. On `SQLGenerationError` or `QueryExecutionError`: status `"Repairing SQL"`; call `generate_sql` once more with the error as feedback; then execute.
6. If the second attempt fails, raise `SQLGenerationError` containing the last SQL and error.
7. Status `"Summarizing results"`; narrate.
8. Return `PipelineResult`.

The execution call is injectable for tests via a module-level `execute_read_only` reference.

### 10.6 Narration

`narrate_answer(question, sql, result, history, model) -> str`:

- System message: expert data analyst; answer only from the returned rows; never invent values; state the row count; mention truncation when true; use short paragraphs or bullets; format money and percentages sensibly; for zero rows, say so and suggest broadening filters.
- User message: question, SQL, columns, row count, truncation flag, and a markdown table of at most 30 rows.
- Invoke the cheap model at effort `None`.
- Fall back to a deterministic summary when the response is empty:
  `"The query returned {row_count} row(s) in {duration_ms} ms."`

No Streamlit imports in `pipeline.py`, `schema.py`, `database.py`, `sql.py`, or `models.py`.

---

## 11. UI

### 11.1 Theme (`.streamlit/config.toml`)

Cobalt ledger. Native theming only; no custom CSS or `unsafe_allow_html`.

```toml
[theme]
baseRadius = "8px"
buttonRadius = "8px"
showWidgetBorder = true
linkUnderline = false
font = "'IBM Plex Sans':https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&display=swap"
headingFont = "'Space Grotesk':https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&display=swap"
codeFont = "'IBM Plex Mono':https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&display=swap"
baseFontSize = 15
headingFontSizes = ["38px", "28px", "22px", "18px", "16px", "14px"]
headingFontWeights = [600, 600, 600, 600, 500, 500]
chartCategoricalColors = ["#1D4ED8", "#B45309", "#0F766E", "#BE123C", "#4D7C0F", "#6D28D9", "#0891B2"]

[theme.light]
primaryColor = "#1D4ED8"
backgroundColor = "#FAF8F3"
secondaryBackgroundColor = "#F1EDE4"
textColor = "#17181C"
linkColor = "#1D4ED8"
borderColor = "#DFD9CC"
dataframeBorderColor = "#DFD9CC"
dataframeHeaderBackgroundColor = "#F1EDE4"
greenColor = "#15803D"
redColor = "#B91C1C"
orangeColor = "#B45309"
blueColor = "#1D4ED8"
violetColor = "#6D28D9"
grayColor = "#57534E"

[theme.dark]
primaryColor = "#2F5FD0"
backgroundColor = "#0E1116"
secondaryBackgroundColor = "#171B22"
textColor = "#E8E6DF"
linkColor = "#8FB4FF"
borderColor = "#2E3540"
dataframeBorderColor = "#2E3540"
dataframeHeaderBackgroundColor = "#171B22"
greenColor = "#4ADE80"
redColor = "#F87171"
orangeColor = "#FBBF24"
blueColor = "#78A6FF"
violetColor = "#A78BFA"
grayColor = "#A8A29E"

[theme.light.sidebar]
backgroundColor = "#F1EDE4"

[theme.dark.sidebar]
backgroundColor = "#0A0D12"
```

### 11.2 Entry (`streamlit_app.py`)

```python
st.set_page_config(
    page_title="BI Chatbot",
    page_icon=":material/query_stats:",
    layout="wide",
)
```

Startup order:

1. `load_dotenv()`.
2. `setup_logger()`.
3. `init_session_state()`.
4. Render sidebar; handle dataset change.
5. Render header.
6. Check `DATABASE_URL` and connection status. If missing or failed, render the setup panel and `st.stop()`.
7. Resolve the selected model; if its key is missing, render a setup message and disable the chat input.
8. Build `SchemaIndex` only when RAG mode and the OpenAI key exists.
9. Build the SQL model at the selected effort and the cheap model at `None`.
10. Render onboarding + chat.

### 11.3 Header

- `st.title("BI Chatbot")`
- `st.caption("Ask your PostgreSQL data in plain English. Get SQL, results, and a written analysis.")`
- `st.container(horizontal=True)` with badges:
  - dataset label (`:material/database:`)
  - schema mode (`:material/schema:`)
  - model + effort (`:material/model_training:`)
  - connection status (`:material/check_circle:` green or `:material/error:` red)
- No divider under the header.

### 11.4 Sidebar

Global settings only:

- `st.selectbox("Dataset", list(DATASETS), format_func=..., key="dataset")`.
- `st.segmented_control("Schema context", options, key="schema_mode")`.
  - Options are `["RAG", "Full schema"]` when `OPENAI_API_KEY` exists; otherwise only `["Full schema"]`.
  - Caption: `"RAG retrieves the most relevant schema sections; Full schema sends the whole document."`
  - When RAG is unavailable: `"Add OPENAI_API_KEY to enable RAG."`
- `st.selectbox("Model", list(MODELS), key="model_choice")`.
- `st.segmented_control("Reasoning effort", labels, key="effort")`.
  - Caption: `"Effort controls SQL-generation depth. Narration always uses the cheap path."`
- Connection block:
  - Badge or caption with latency and server version.
  - `st.button("Test connection", icon=":material/refresh:")` clears the cached check and reruns.
- `st.button("Clear chat", icon=":material/delete_sweep:", type="tertiary", on_click=clear_chat)`.
- `with st.expander("About", icon=":material/info:"): render_about()`.

### 11.5 Onboarding (no messages)

- Bordered dataset card:
  - `st.subheader(dataset.label)`.
  - `st.caption(dataset.description)`.
  - Horizontal badges: schema prefix, table count, default schema mode.
  - `st.pills("Suggested questions", dataset.example_questions, label_visibility="collapsed")`.
  - `with st.expander("More example questions", icon=":material/lightbulb:")`: grouped example questions plus follow-up examples.
  - The view returns the selected suggestion (or `None`) so the chat view can run it immediately.
- `with st.expander("How it works", icon=":material/route:"):` five accurate steps:
  1. Rewrite the follow-up into a standalone question.
  2. Select schema context with RAG or the full document.
  3. Generate PostgreSQL, then validate it.
  4. Execute read-only with a timeout and row cap.
  5. Summarize the rows and show the evidence.

### 11.6 Chat

- Render `st.session_state.messages` in order.
- User message: markdown.
- Assistant message:
  - `st.markdown(answer)`.
  - Metadata caption: `{rows} rows · {duration} ms · {model} · {schema_mode}` and `"showing first 500"` when truncated.
  - Result card in a bordered container:
    - `st.dataframe` with `hide_index=True`, `width="stretch"`.
    - Auto-chart when `chart_spec` returns a configuration.
    - `st.download_button("Download CSV", ...)`.
  - `with st.expander("SQL", icon=":material/code:")`: `st.code(sql, language="sql")`.
  - `with st.expander("Schema context", icon=":material/schema:")`: chunk titles and truncated previews.
- The onboarding view provides the suggested pills before the first message; selecting one runs the pipeline immediately.
- `st.chat_input("Ask a question about this dataset.")`, disabled with a caption when the selected model key is missing.
- Pipeline status: `with st.chat_message("assistant"), st.status("Working through your question.", expanded=False) as status:` and `status.update(label=...)` from `on_status`.
- On success: render the answer, append the assistant message with all result fields, and `status.update(label="Answer ready", state="complete")`.
- On failure: `status.update(label="Could not answer", state="error")`, `st.error(...)`; keep the user message; do not append an assistant message.
- No `st.rerun()` after answering.

### 11.7 Result dataframe and chart

`result_dataframe(result) -> pd.DataFrame`:

- Build a DataFrame from `columns` and `rows`.
- Coerce object columns to numeric when every non-null value is `int`, `float`, or `Decimal`.
- Convert `date`, `datetime`, and `Decimal` values to display-friendly Python types.
- Keep the original column order.

`chart_spec(df) -> ChartSpec | None`:

- `ChartSpec(kind: Literal["bar", "line"], x: str, y: str, caption: str)`.
- Line chart when `x` is a datetime column or the first column name matches `year|month|quarter|date|period` and is numeric.
- Bar chart when there is at least one non-numeric column with 2-50 unique values and at least one numeric column.
- Otherwise `None`.
- Cap chart data at 100 rows, sorted by the y value descending for bar charts.
- Caption states the aggregation is raw rows, not a rollup.

### 11.8 About

- **Model card:** GPT-6 Luna (`gpt-6-luna`, OpenAI), Claude Haiku 5.5 (`claude-haiku-5-5`, Anthropic), effort levels and default, embedding model `text-embedding-3-large`, dataset registry, PostgreSQL read-only execution.
- **Workflow:** condense -> schema -> SQL -> validate -> execute -> narrate.
- **Privacy:** questions, generated SQL, and result previews are sent to the selected model provider; RAG embeddings are sent to OpenAI; the database URL stays server-side.
- **Limitations:** LLM-generated SQL can be wrong; the SQL expander is the evidence; queries are read-only and capped at 500 rows; charts are deterministic raw-row views; no write operations.
- **Author:** Muhammad Cikal Merdeka, with email, GitHub, and LinkedIn links.

---

## 12. Errors, logging, and security

- Missing `DATABASE_URL` -> setup panel with `.env` instructions; no traceback.
- Database unreachable -> setup panel with the connection message and a retry instruction.
- Missing selected model key -> sidebar error/caption; chat input disabled; switching models remains possible.
- Missing OpenAI key + RAG selected -> force Full schema; explain in the sidebar.
- Missing schema file -> `SchemaError`; UI error; no traceback.
- Invalid SQL after one repair -> `SQLGenerationError` with a short reason; UI error; SQL shown in an expander when available.
- Query failure after one repair -> `QueryExecutionError` message; UI error.
- Narration failure -> deterministic fallback summary; the result table still renders.
- Logging:
  - `setup_logger("bi_chatbot", log_file=LOG_DIR / "app.log")`.
  - Child loggers via `get_logger(name)`.
  - Console at `INFO`; file at `DEBUG`.
  - No duplicate handlers on reruns.
  - Never log secret values or the DSN.
  - Log model, dataset, schema mode, SQL duration, row count, and exception tracebacks.
- No `st.*` calls in domain modules.
- No `unsafe_allow_html`.

---

## 13. Removals

Delete after migration:

- `src/app_single_basic.py`
- `src/app_single_rag.py`
- `src/app_multi_basic.py`
- `src/app_multi_rag.py`
- `src/config/`
- `src/core/`
- `src/db/`
- `src/utils/`
- `src/__init__.py`
- `src/STRUCTURE.md`
- `src/` once empty

Move:

- `src/faiss_index_store/` -> `faiss_index_store/`.
- The three setup scripts -> one `scripts/seed_database.py`.

Remove specific dead code:

- `LLMClient` raw-SDK branching; replaced by `build_language_model`.
- `MODEL_OPTIONS` display-name-to-ID mapping that ignores values.
- `PROJECT_ROOT` duplicated in `logging_config.py`; centralize in `config.py`.
- Fixed-footer CSS and `unsafe_allow_html`.
- Always-on debug rows; replaced by result cards and expanders.
- `SQL_GENERATION_SYSTEM_PROMPT_SINGLE_TABLE`; replaced by a schema doc plus the unified prompt.
- `SCHEMA_DESCRIPTIONS` hardcoded list in `app_single_rag.py`.
- `sys.path.insert(...)` hacks.
- Unused imports (`os`, `sys`, duplicate prompt imports) from all entry points.
- Stale README claims about GPT-4.1 mini, Claude Haiku 4.5, `.env` deployment, and four app variants.

Keep:

- `data/` (CSVs and schema docs).
- `assets/`.
- `logs/`.
- `reference_revamp/`.
- `docs/FAISS short explanation.txt`.

---

## 14. Dependencies and project configuration

Runtime dependencies:

- `faiss-cpu`
- `langchain-anthropic`
- `langchain-community`
- `langchain-core`
- `langchain-openai`
- `langchain-text-splitters`
- `pandas`
- `psycopg2-binary`
- `python-dotenv`
- `streamlit`

Remove direct declarations that are only transitive after the migration: `langchain` (the meta package), `numpy`, `openai`, and `anthropic`. The provider SDKs remain installed through the LangChain wrappers. `uv lock` and `uv sync` must be run after editing.

Development dependencies:

```toml
[dependency-groups]
dev = ["pytest", "ruff"]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py314"
```

`requirements.txt` mirrors runtime dependencies only.

`.gitignore` remains as-is; `faiss_index_store/` stays ignored. Add `.pytest_cache/` and `.ruff_cache/`.

---

## 15. Testing and verification

### 15.1 Unit tests

`tests/conftest.py`:

- `FakeChatModel` with programmable responses and call capture.
- `FakeSchemaIndex` returning fixed `SchemaChunk`s.
- `FakeCursor` and `FakeConnection` for database tests.
- Fixture `dataset_spec` pointing at a temporary schema file.

`tests/test_config.py`:

- All dataset schema paths exist.
- `DATASETS` keys and defaults are valid.
- `get_secret` prefers environment over Streamlit secrets.
- `get_secret` returns `None` when missing.

`tests/test_models.py`:

- Registry contains exactly GPT-6 Luna and Claude Haiku 5.5 with the correct IDs.
- OpenAI effort mapping for all four levels; no `temperature`; `max_tokens=8192`.
- Anthropic effort mapping; `None` disables thinking.
- Missing key raises `MissingAPIKeyError`.
- Unknown model raises `ValueError`.

`tests/test_sql.py`:

- Fenced SQL is cleaned.
- Trailing semicolons are removed.
- `SELECT` and `WITH` are accepted.
- `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE` are rejected.
- `WITH x AS (DELETE ...)` is rejected.
- `SELECT ... INTO` is rejected.
- Keywords inside single-quoted strings, quoted identifiers, and comments are ignored.
- Multiple statements are rejected.
- Empty SQL is rejected.

`tests/test_schema.py`:

- `split_schema` keeps a small markdown table in one chunk.
- Long sections are split without losing the heading title.
- `select_schema_context` returns the full document in Full schema mode.
- RAG mode calls the retriever and joins chunk content.
- RAG mode without an index raises `SchemaError`.
- Missing schema file raises `SchemaError`.

`tests/test_database.py`:

- `execute_read_only` sets the session read-only.
- It sets `statement_timeout`.
- It fetches `row_limit + 1` and marks truncation.
- It maps `cursor.description` to column names.
- It rolls back and closes on success and on error.
- It raises `QueryExecutionError` with the database message.
- `check_connection` returns `ok=False` when the DSN is missing.

`tests/test_pipeline.py`:

- No history -> no condensation call.
- History -> condensation is used for schema selection.
- Valid SQL -> narration and `PipelineResult`.
- Invalid SQL -> one repair call, then success.
- Database error -> one repair call, then success.
- Two failures -> `SQLGenerationError`.
- Zero rows -> narration still runs.
- Truncated result is passed to narration.
- Empty narration -> deterministic fallback.

`tests/test_ui.py`:

- Bar chart for categorical + numeric.
- Line chart for a year column.
- No chart for a single numeric column with no dimension.
- DataFrame conversion coerces `Decimal` to numeric.

`tests/test_app_smoke.py`:

- Set test env values; monkeypatch `get_secret`, model key lookups, and `check_connection`.
- Force `schema_mode="Full schema"` so no FAISS or embeddings call occurs.
- `AppTest.from_file("streamlit_app.py").run()`.
- Assert no exception, title `BI Chatbot`, dataset selector, suggested pills, and chat input.
- Missing `DATABASE_URL` -> setup panel, no exception.

### 15.2 Commands

```bash
uv run pytest
uv run ruff check .
uv run streamlit run streamlit_app.py
```

Manual verification:

1. Boot with all keys; confirm header badges and connection status.
2. Ask an Olist question in RAG mode; verify SQL, table, chart, CSV, narrative.
3. Switch to Full schema; ask the same question; verify the schema-context expander.
4. Ask a follow-up that depends on the previous result.
5. Switch to WRS; verify chat clears and the dataset card changes.
6. Switch to Sales; verify Full schema default and a working query.
7. Switch models and effort; verify the header badge updates.
8. Ask a question likely to produce invalid SQL; verify the repair loop or a clean error.
9. Clear chat; verify messages reset.
10. Toggle light/dark mode; verify contrast and fonts.
11. Disconnect the database URL; verify the setup panel and retry.
12. Run one real read-only query against Neon and confirm the 500-row cap on a detail query.

---

## 16. Acceptance criteria

- `streamlit run streamlit_app.py` starts the app; no `src/` imports remain.
- The app renders a setup panel without keys and does not traceback.
- `AppTest` smoke tests pass.
- Sales, Olist, and WRS are selectable; dataset changes clear the chat and apply the default schema mode.
- RAG and Full schema both work; RAG is disabled gracefully without an OpenAI key.
- GPT-6 Luna and Claude Haiku 5.5 are the only selectable models.
- Effort None/Low/Medium/High is selectable; default is Low; narration and condensation use None.
- No `temperature` is passed to either model; `max_tokens=8192`.
- SQL is read-only, validated, timeout-bound, and capped at 500 rows with a visible truncation notice.
- Invalid SQL or a database error triggers exactly one repair attempt.
- Follow-up questions use prior question/SQL context and a condensed retrieval question.
- Assistant turns show a dataframe, optional auto-chart, CSV download, SQL expander, and schema-context expander.
- No custom CSS or `unsafe_allow_html`.
- `src/` is removed; FAISS indexes live at the project root and remain gitignored.
- `scripts/seed_database.py` runs with `--dataset sales|olist|wrs|all`.
- `uv run pytest` passes.
- `uv run ruff check .` passes.
- README and `.env.example` match the new architecture and launch command.

---

## 17. Risks and tradeoffs

| Risk / tradeoff | Mitigation / note |
|---|---|
| Full WRS schema is ~25k chars per query | RAG is the default for WRS; Full schema is an explicit choice |
| LLM-generated SQL can be wrong | One repair attempt, SQL shown as evidence, read-only guard |
| Retry doubles worst-case LLM cost for failed questions | Only on validation or execution failure; capped at one retry |
| Neon cold start adds latency | Connection check cached 60s; spinner via `st.status` |
| FAISS indexes are gitignored and absent on a fresh deploy | Built on first RAG use; status message and OpenAI key required |
| `text-embedding-3-large` is OpenAI-only | RAG requires OpenAI; Full schema mode works with Claude alone |
| Row cap truncates detail queries | Visible notice and CSV of the capped set; aggregations are unaffected |
| Decimal/date values from psycopg2 | Converted in `ui.result_dataframe`; tests cover the conversion |
| Model IDs can change | Centralized registry; one-line updates per model |
| Space Grotesk/IBM Plex fonts require network | Streamlit falls back to system fonts; layout remains usable |
| The app remains single-user with no auth | Documented limitation; database is read-only |
