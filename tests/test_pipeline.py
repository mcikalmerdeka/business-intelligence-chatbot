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

    with pytest.raises(SQLGenerationError) as exc_info:
        ask_database(
            "How many?",
            dataset=DATASETS["sales"],
            schema_mode="Full schema",
            schema_index=None,
            sql_model=sql_model,
            cheap_model=cheap,
            dsn="postgresql://test",
        )

    assert exc_info.value.sql == "DROP TABLE sales.sales"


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
