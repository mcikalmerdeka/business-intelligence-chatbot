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
    monkeypatch.setattr(database.psycopg2, "connect", lambda dsn, **kwargs: connection)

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
    monkeypatch.setattr(database.psycopg2, "connect", lambda dsn, **kwargs: connection)

    def boom(sql, params=None):
        raise psycopg2.OperationalError("boom")

    cursor.execute = boom

    with pytest.raises(QueryExecutionError, match="boom"):
        execute_read_only("postgresql://test", "SELECT 1")

    assert connection.rolled_back and connection.closed


def test_execute_requires_dsn():
    with pytest.raises(QueryExecutionError):
        execute_read_only(None, "SELECT 1")


def test_cleanup_failure_does_not_mask_result(monkeypatch):
    cursor = FakeCursor(rows=[(1, 2)])
    connection = FakeConnection(cursor)

    def broken_rollback():
        raise psycopg2.OperationalError("connection lost")

    connection.rollback = broken_rollback
    monkeypatch.setattr(database.psycopg2, "connect", lambda dsn, **kwargs: connection)

    result = execute_read_only("postgresql://test", "SELECT 1")

    assert result.row_count == 1


def test_execute_passes_connect_timeout(monkeypatch):
    captured = {}
    cursor = FakeCursor(rows=[(1, 2)])
    connection = FakeConnection(cursor)

    def connect(dsn, **kwargs):
        captured.update(kwargs)
        return connection

    monkeypatch.setattr(database.psycopg2, "connect", connect)

    execute_read_only("postgresql://test", "SELECT 1")

    assert captured["connect_timeout"] == 10


def test_check_connection_reports_failure():
    status = database.check_connection(None)
    assert status.ok is False
    assert "DATABASE_URL" in status.message

