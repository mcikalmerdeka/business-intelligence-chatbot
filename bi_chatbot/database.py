"""PostgreSQL connection checks and read-only query execution."""

from __future__ import annotations

import time
from dataclasses import dataclass

import psycopg2

from .config import (
    CONNECT_TIMEOUT_SECONDS,
    MAX_RESULT_ROWS,
    STATEMENT_TIMEOUT_MS,
)
from .logging_config import get_logger

logger = get_logger("database")


class DatabaseError(Exception):
    """Base error for database failures with a user-readable message."""


class QueryExecutionError(DatabaseError):
    """Raised when a query cannot be executed safely."""


@dataclass(frozen=True)
class ConnectionStatus:
    ok: bool
    message: str
    latency_ms: int | None = None
    server_version: str | None = None


@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    rows: tuple[tuple, ...]
    row_count: int
    truncated: bool
    duration_ms: int


def _close_resources(cursor, connection, *, rollback: bool) -> None:
    """Close resources without masking the original failure."""
    if cursor is not None:
        try:
            cursor.close()
        except Exception:
            logger.warning("Could not close the database cursor", exc_info=True)

    if connection is not None:
        if rollback:
            try:
                connection.rollback()
            except Exception:
                logger.warning("Could not roll back the transaction", exc_info=True)
        try:
            connection.close()
        except Exception:
            logger.warning("Could not close the database connection", exc_info=True)


def check_connection(dsn: str | None) -> ConnectionStatus:
    """Check the DSN and report latency plus server version."""
    if not dsn:
        return ConnectionStatus(
            ok=False,
            message="DATABASE_URL is not configured. Add it to your .env file.",
        )

    started = time.perf_counter()
    connection = None
    cursor = None
    try:
        connection = psycopg2.connect(dsn, connect_timeout=CONNECT_TIMEOUT_SECONDS)
        cursor = connection.cursor()
        cursor.execute("SELECT version()")
        row = cursor.fetchone()
        version = str(row[0]) if row else None
        latency = int((time.perf_counter() - started) * 1000)
        return ConnectionStatus(
            ok=True,
            message="Connected",
            latency_ms=latency,
            server_version=version,
        )
    except Exception as exc:  # noqa: BLE001 - surface the reason instead of a traceback
        latency = int((time.perf_counter() - started) * 1000)
        logger.warning("Database connection check failed: %s", exc)
        return ConnectionStatus(
            ok=False,
            message=f"Could not connect to the database: {exc}",
            latency_ms=latency,
        )
    finally:
        _close_resources(cursor, connection, rollback=False)


def execute_read_only(
    dsn: str | None,
    sql: str,
    row_limit: int = MAX_RESULT_ROWS,
    timeout_ms: int = STATEMENT_TIMEOUT_MS,
) -> QueryResult:
    """Run one query in a read-only transaction with a timeout and row cap."""
    if not dsn:
        raise QueryExecutionError(
            "DATABASE_URL is not configured. Add it to your .env file."
        )

    connection = None
    cursor = None
    started = time.perf_counter()

    try:
        connection = psycopg2.connect(dsn, connect_timeout=CONNECT_TIMEOUT_SECONDS)
        connection.set_session(readonly=True, autocommit=False)
        cursor = connection.cursor()

        # timeout_ms is an internal integer, never model output.
        cursor.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
        cursor.execute(sql)

        if cursor.description is None:
            raise QueryExecutionError("The query did not return a result set.")

        columns = tuple(column[0] for column in cursor.description)
        fetched = cursor.fetchmany(row_limit + 1)
        truncated = len(fetched) > row_limit
        rows = tuple(tuple(row) for row in fetched[:row_limit])
        duration = int((time.perf_counter() - started) * 1000)

        logger.info(
            "Query executed: rows=%d truncated=%s duration_ms=%d",
            len(rows),
            truncated,
            duration,
        )
        return QueryResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            duration_ms=duration,
        )
    except QueryExecutionError:
        raise
    except psycopg2.Error as exc:
        logger.exception("Query execution failed")
        raise QueryExecutionError(f"Query failed: {exc}") from exc
    finally:
        _close_resources(cursor, connection, rollback=True)

