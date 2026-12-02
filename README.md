# BI Chatbot

![Project Header](assets/Project%20Header.jpg)

Ask a PostgreSQL database questions in plain English. The app retrieves the relevant schema, generates a read-only SQL query, runs it, and explains the result with a table, an optional chart, the SQL, and the schema evidence.

Built with Streamlit and LangChain. The revamp replaced four divergent entry points with one app, added a safe SQL execution layer, and moved the models to **GPT-6 Luna** and **Claude Haiku 5.5** with selectable reasoning effort.

## Features

- **Three datasets in one app:** Sales (single table), Olist E-Commerce, and WRS EHR Healthcare.
- **Two schema strategies:** RAG retrieval over a FAISS index, or the full schema document.
- **Follow-up memory:** recent questions, answers, and generated SQL are carried into the next turn.
- **SQL repair:** a validation or database error is fed back to the model once before surfacing a clean error.
- **Read-only execution:** SELECT/WITH validation, a read-only transaction, a 15s statement timeout, and a 500-row cap.
- **Result card:** dataframe, automatic bar/line chart when the shape is simple, CSV download, SQL expander, and schema-context expander.
- **Model and effort control:** GPT-6 Luna or Claude Haiku 5.5; effort `None`, `Low`, `Medium`, or `High`, default `Low`.
- **Native theming:** the Cobalt ledger light/dark theme lives in `.streamlit/config.toml`; no custom CSS.

## Architecture

```text
streamlit_app.py                  # composition root: page config, state, sidebar, routing
.streamlit/config.toml            # Cobalt ledger theme
bi_chatbot/
  config.py                       # paths, dataset registry, constants, secret lookup
  logging_config.py               # console + logs/app.log
  models.py                       # ModelSpec, MODELS, build_language_model
  prompts.py                      # SQL generation, narration, condensation
  schema.py                       # schema loading, markdown-aware chunking, FAISS index
  database.py                     # connection check, read-only execution, QueryResult
  sql.py                          # SQL cleaning and read-only validation
  pipeline.py                     # condense -> schema -> SQL -> execute -> narrate
  ui.py                           # result dataframe, chart rules, SQL/schema evidence
  views/
    setup.py                      # missing-key / database-unreachable panels
    onboarding.py                 # dataset card, suggested questions, how it works
    chat.py                       # history, input, status, errors
    about.py                      # model card, privacy, limitations
scripts/
  seed_database.py                # load the CSV datasets into Neon Postgres
tests/                            # unit tests + AppTest smoke tests
data/                             # CSV datasets and schema documentation
faiss_index_store/                # local RAG index cache (gitignored)
```

The domain layer (`config`, `models`, `sql`, `database`, `schema`, `pipeline`) does not import Streamlit, so it is testable without a browser.

## How it works

1. **Rewrite** a follow-up into a standalone analytics question when history exists.
2. **Select schema** with RAG retrieval or the full schema document.
3. **Generate SQL** with the selected model at the selected reasoning effort.
4. **Validate and execute** read-only, with a timeout and row cap.
5. **Repair once** if SQL validation or execution fails.
6. **Narrate** the rows with the cheap model path (`effort=None`).
7. **Show evidence:** answer, result table, chart, CSV, SQL, and schema context.

## Datasets

| Key | Label | Schema | Tables | Default schema mode |
|---|---|---|---|---|
| `sales` | Sales (single table) | `sales` | 1 | Full schema |
| `olist` | Olist E-Commerce | `olist` | 8 | RAG |
| `wrs` | WRS EHR Healthcare | `wrs` | 8 | RAG |

Schema documentation lives next to each CSV set under `data/`. The app reads it; the model never guesses columns.

## Quick start

### 1. Install

```bash
uv sync
```

Python 3.14 is required.

### 2. Configure

Create `.env` in the project root:

```env
DATABASE_URL=postgresql://user:password@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
```

`OPENAI_API_KEY` is required for RAG embeddings and for GPT-6 Luna. Claude can use Full schema mode without an OpenAI key.

### 3. Seed the database (only when needed)

The app expects the data to exist in Neon. The seed script creates the `sales`, `olist`, and `wrs` schemas and loads the CSVs:

```bash
uv run python -m scripts.seed_database --dataset all
```

Use `--recreate` to drop and recreate existing tables. Without it, existing tables are skipped.

### 4. Run

```bash
uv run streamlit run streamlit_app.py
```

## Models and effort

| UI label | GPT-6 Luna | Claude Haiku 5.5 |
|---|---|---|
| None | `reasoning_effort="none"` | `thinking={"type": "disabled"}`, `effort="low"` |
| Low | `reasoning_effort="low"` | `effort="low"` |
| Medium | `reasoning_effort="medium"` | `effort="medium"` |
| High | `reasoning_effort="high"` | `effort="high"` |

- Default effort: **Low**.
- SQL generation uses the selected effort.
- Follow-up rewriting and narration use `None` to keep cost down.
- Neither model receives `temperature`; `max_tokens=8192`.

## Safety

- Only one `SELECT` or `WITH` statement is accepted.
- DML, DDL, comments that hide statements, and `SELECT INTO` are rejected.
- The database session is read-only, so the guard is enforced twice.
- Queries time out after 15 seconds.
- Detail results are capped at 500 rows; the UI shows when truncation occurred.
- The database URL stays server-side.

## Tests

```bash
uv run pytest
uv run ruff check .
```

The suite covers configuration, model/effort mapping, SQL validation, read-only execution, schema chunking and FAISS retrieval, the repair pipeline, result rendering, and `AppTest` smoke tests for onboarding, missing keys, and RAG fallback.

## Limitations

- Model-generated SQL can be wrong. The SQL expander is the evidence; rephrase or narrow the question when needed.
- The app never writes to the database.
- Charts are deterministic raw-row views, not designed dashboards.
- RAG needs `OPENAI_API_KEY`; Full schema mode is the fallback.
- The app assumes a single local user; there is no authentication or per-user isolation.

## Contact

Muhammad Cikal Merdeka

- Email: [mcikalmerdeka@gmail.com](mailto:mcikalmerdeka@gmail.com)
- GitHub: [github.com/mcikalmerdeka](https://github.com/mcikalmerdeka)
- LinkedIn: [linkedin.com/in/mcikalmerdeka](https://www.linkedin.com/in/mcikalmerdeka)
