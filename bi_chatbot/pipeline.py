"""Query orchestration: condense, select schema, generate SQL, execute, narrate."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from .config import MAX_HISTORY_MESSAGES, MAX_SQL_HISTORY_TURNS, DatasetSpec
from .database import QueryExecutionError, QueryResult, execute_read_only
from .logging_config import get_logger
from .prompts import (
    CONDENSE_INSTRUCTIONS,
    NARRATION_SYSTEM_PROMPT,
    build_sql_system_prompt,
)
from .schema import (
    SchemaChunk,
    SchemaRetriever,
    select_schema_context,
)
from .sql import UnsafeQueryError, clean_sql, validate_read_only

logger = get_logger("pipeline")


class PipelineError(Exception):
    """Base error for the question-to-answer pipeline."""


class SQLGenerationError(PipelineError):
    """Raised when the model cannot produce a valid read-only query."""

    def __init__(self, message: str, *, sql: str | None = None) -> None:
        super().__init__(message)
        self.sql = sql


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


def _status(callback: Callable[[str], None] | None, message: str) -> None:
    if callback is not None:
        callback(message)


def _response_text(response: Any) -> str:
    text = getattr(response, "text", None)
    if text:
        return str(text)

    content = getattr(response, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "\n".join(part for part in parts if part)

    return str(response)


def _history_messages(history: list[dict[str, Any]]) -> list:
    messages: list = []
    for message in history[-MAX_HISTORY_MESSAGES:]:
        content = str(message.get("content", "")).strip()
        if not content:
            continue
        if message.get("role") == "user":
            messages.append(HumanMessage(content=content))
        elif message.get("role") == "assistant":
            messages.append(AIMessage(content=content))
    return messages


def _sql_history_blocks(history: list[dict[str, Any]]) -> list[str]:
    blocks: list[str] = []
    for index, message in enumerate(history):
        if message.get("role") != "assistant" or not message.get("sql"):
            continue
        question = next(
            (
                str(previous.get("content", ""))
                for previous in reversed(history[:index])
                if previous.get("role") == "user"
            ),
            "",
        )
        blocks.append(f"Question: {question}\nSQL:\n{message['sql']}")
    return blocks[-MAX_SQL_HISTORY_TURNS:]


def condense_question(
    question: str,
    history: list[dict[str, Any]],
    model: BaseChatModel,
) -> str:
    """Rewrite a follow-up into a standalone question; no-op without history."""
    if not history:
        return question

    messages = [
        *_history_messages(history),
        HumanMessage(
            content=(
                f"{CONDENSE_INSTRUCTIONS}\n\n"
                f"Follow-up question: {question}\n\n"
                "Standalone question:"
            )
        ),
    ]

    try:
        rewritten = _response_text(model.invoke(messages)).strip()
        return rewritten or question
    except Exception:
        logger.exception("Could not condense the follow-up question")
        return question


def generate_sql(
    question: str,
    schema_text: str,
    schema_prefix: str,
    history: list[dict[str, Any]],
    model: BaseChatModel,
    feedback: str | None = None,
) -> str:
    """Ask the model for SQL, then clean and validate it."""
    parts = [
        *_sql_history_blocks(history),
        f"Question: {question}",
    ]
    if feedback:
        parts.append(
            "The previous attempt failed with the following error. "
            f"Correct the query.\nError: {feedback}"
        )

    messages = [
        SystemMessage(content=build_sql_system_prompt(schema_text, schema_prefix)),
        HumanMessage(content="\n\n".join(parts)),
    ]

    response = model.invoke(messages)
    sql = clean_sql(_response_text(response))
    if not sql:
        raise SQLGenerationError("The model returned an empty SQL response.", sql=sql or None)

    try:
        validate_read_only(sql)
    except UnsafeQueryError as exc:
        raise SQLGenerationError(f"The generated SQL was rejected: {exc}", sql=sql) from exc

    return sql


def _format_result_preview(result: QueryResult, max_rows: int = 30) -> str:
    if result.row_count == 0:
        return "No rows returned."

    header = "| " + " | ".join(result.columns) + " |"
    separator = "|" + "|".join("---" for _ in result.columns) + "|"
    lines = [header, separator]

    for row in result.rows[:max_rows]:
        cells = [
            str(value).replace("|", "\\|").replace("\n", " ")
            for value in row
        ]
        lines.append("| " + " | ".join(cells) + " |")

    if result.row_count > max_rows:
        lines.append(
            f"\n(showing the first {max_rows} of {result.row_count} returned rows)"
        )
    return "\n".join(lines)


def narrate_answer(
    question: str,
    sql: str,
    result: QueryResult,
    history: list[dict[str, Any]],
    model: BaseChatModel,
) -> str:
    """Turn a result set into a written answer; fall back on failure."""
    preview = _format_result_preview(result)
    content = (
        f"Question: {question}\n\n"
        f"SQL:\n{sql}\n\n"
        f"Columns: {', '.join(result.columns)}\n"
        f"Rows returned: {result.row_count}\n"
        f"Truncated: {'yes' if result.truncated else 'no'}\n\n"
        f"Result preview:\n{preview}"
    )

    messages = [
        SystemMessage(content=NARRATION_SYSTEM_PROMPT),
        *_history_messages(history),
        HumanMessage(content=content),
    ]

    try:
        answer = _response_text(model.invoke(messages)).strip()
        if answer:
            return answer
    except Exception:
        logger.exception("Could not narrate the query result")

    suffix = " Only the first rows are shown." if result.truncated else ""
    return (
        f"The query returned {result.row_count} row(s) in {result.duration_ms} ms."
        f"{suffix}"
    )


def ask_database(
    question: str,
    *,
    dataset: DatasetSpec,
    schema_mode: str,
    schema_index: SchemaRetriever | None,
    sql_model: BaseChatModel,
    cheap_model: BaseChatModel,
    dsn: str,
    chat_history: list[dict[str, Any]] | None = None,
    on_status: Callable[[str], None] | None = None,
) -> PipelineResult:
    """Run the full question-to-answer workflow with one SQL repair retry."""
    history = chat_history or []

    standalone_question = question
    if history:
        _status(on_status, "Rewriting follow-up")
        standalone_question = condense_question(question, history, cheap_model)

    _status(on_status, "Selecting schema context")
    context = select_schema_context(
        dataset,
        schema_mode,
        standalone_question,
        schema_index,
    )

    query_result: QueryResult | None = None
    sql = ""
    last_error: str | None = None
    last_sql: str | None = None

    for attempt in (1, 2):
        _status(on_status, "Writing SQL" if attempt == 1 else "Repairing SQL")
        try:
            sql = generate_sql(
                standalone_question,
                context.text,
                dataset.schema_prefix,
                history,
                sql_model,
                feedback=last_error,
            )
            _status(on_status, "Running query")
            query_result = execute_read_only(dsn, sql)
            break
        except (SQLGenerationError, QueryExecutionError) as exc:
            last_error = str(exc)
            last_sql = getattr(exc, "sql", None) or sql or None
            logger.warning("SQL attempt %d failed: %s", attempt, last_error)
            if attempt == 2:
                raise SQLGenerationError(
                    "I could not produce a valid query after two attempts. "
                    f"{last_error}",
                    sql=last_sql,
                ) from exc

    if query_result is None:
        raise SQLGenerationError("The query did not run.")

    _status(on_status, "Summarizing results")
    answer = narrate_answer(
        question,
        sql,
        query_result,
        history,
        cheap_model,
    )

    logger.info(
        "Answered dataset=%s mode=%s sql_chars=%d rows=%d duration_ms=%d",
        dataset.key,
        context.mode,
        len(sql),
        query_result.row_count,
        query_result.duration_ms,
    )

    return PipelineResult(
        answer=answer,
        sql=sql,
        columns=query_result.columns,
        rows=query_result.rows,
        row_count=query_result.row_count,
        truncated=query_result.truncated,
        duration_ms=query_result.duration_ms,
        standalone_question=standalone_question,
        schema_mode=context.mode,
        schema_chunks=context.chunks,
    )
