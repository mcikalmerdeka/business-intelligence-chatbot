"""Presentation helpers for result tables, charts, SQL, and schema evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

import pandas as pd
import streamlit as st

from .config import MAX_RESULT_ROWS
from .database import QueryResult

_TEMPORAL_NAME = re.compile(r"year|month|quarter|date|period", re.IGNORECASE)
_NUMERIC_TYPES = (int, float, Decimal)


def _unique_columns(columns) -> list[str]:
    """Make duplicate SQL column names safe for pandas indexing."""
    seen: dict[str, int] = {}
    result: list[str] = []
    for column in columns:
        name = str(column)
        if name in seen:
            seen[name] += 1
            result.append(f"{name}_{seen[name]}")
        else:
            seen[name] = 0
            result.append(name)
    return result


@dataclass(frozen=True)
class ChartSpec:
    kind: Literal["bar", "line"]
    x: str
    y: str
    caption: str


def result_dataframe(result: QueryResult) -> pd.DataFrame:
    """Build a display dataframe and coerce Decimal columns to numeric."""
    frame = pd.DataFrame(
        [tuple(row) for row in result.rows],
        columns=_unique_columns(result.columns),
    )

    for position in range(len(frame.columns)):
        series = frame.iloc[:, position]
        if series.dtype != object:
            continue
        values = series.dropna()
        if values.empty:
            continue
        if all(isinstance(value, _NUMERIC_TYPES) and not isinstance(value, bool) for value in values):
            series = series.map(
                lambda value: float(value) if isinstance(value, Decimal) else value
            )
            frame.iloc[:, position] = pd.to_numeric(series, errors="coerce")

    return frame


def _is_temporal(series: pd.Series, name: str) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    if _TEMPORAL_NAME.search(name):
        return True

    values = series.dropna()
    if values.empty:
        return False
    return isinstance(values.iloc[0], (date, datetime))


def chart_spec(frame: pd.DataFrame) -> ChartSpec | None:
    """Choose a simple, honest chart for a result shape."""
    if frame.empty or len(frame.columns) < 2:
        return None

    x = str(frame.columns[0])
    numeric_columns = [
        str(column)
        for column in frame.columns
        if pd.api.types.is_numeric_dtype(frame[column])
    ]
    if not numeric_columns:
        return None

    if _is_temporal(frame[x], x):
        y = next((column for column in numeric_columns if column != x), None)
        if y is None:
            return None
        return ChartSpec(
            kind="line",
            x=x,
            y=y,
            caption=f"{y} over {x} · raw rows",
        )

    dimension = next(
        (
            str(column)
            for column in frame.columns
            if not pd.api.types.is_numeric_dtype(frame[column])
        ),
        None,
    )
    if dimension is not None:
        unique_values = frame[dimension].nunique(dropna=True)
        if 2 <= unique_values <= 50:
            return ChartSpec(
                kind="bar",
                x=dimension,
                y=numeric_columns[0],
                caption=f"{numeric_columns[0]} by {dimension} · raw rows",
            )

    if x in numeric_columns and len(numeric_columns) >= 2:
        return ChartSpec(
            kind="line",
            x=x,
            y=numeric_columns[1],
            caption=f"{numeric_columns[1]} by {x} · raw rows",
        )

    return None


def format_duration(milliseconds: int) -> str:
    """Format a query duration for the result caption."""
    if milliseconds < 1000:
        return f"{milliseconds} ms"
    return f"{milliseconds / 1000:.1f} s"


def escape_currency(text: str) -> str:
    """Escape dollar signs so Streamlit Markdown does not parse currency as LaTeX."""
    return re.sub(r"(?<!\\)\$", r"\\$", text)


def render_result_card(message: dict) -> None:
    """Render a stored assistant turn's result set, chart, and CSV."""
    result = QueryResult(
        columns=tuple(message.get("columns", ())),
        rows=tuple(tuple(row) for row in message.get("rows", ())),
        row_count=int(message.get("row_count", 0)),
        truncated=bool(message.get("truncated", False)),
        duration_ms=int(message.get("duration_ms", 0)),
    )
    frame = result_dataframe(result)
    message_id = str(message.get("message_id", "current"))

    with st.container(border=True):
        caption = f"{result.row_count:,} rows · {format_duration(result.duration_ms)}"
        if result.truncated:
            caption += f" · showing the first {MAX_RESULT_ROWS}"
        st.caption(caption)

        st.dataframe(frame, hide_index=True, width="stretch")

        spec = chart_spec(frame)
        if spec is not None:
            if spec.kind == "bar":
                chart_data = frame.sort_values(spec.y, ascending=False).head(100)
            else:
                chart_data = frame.head(100)
            st.caption(spec.caption)
            if spec.kind == "bar":
                st.bar_chart(chart_data, x=spec.x, y=spec.y)
            else:
                st.line_chart(chart_data, x=spec.x, y=spec.y)

        dataset_key = str(message.get("dataset_key", "query"))
        st.download_button(
            "Download CSV",
            data=frame.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{dataset_key}_{result.row_count}_rows.csv",
            mime="text/csv",
            icon=":material/download:",
            key=f"download_{message_id}",
        )


def render_sql(sql: str) -> None:
    """Show the generated SQL as evidence."""
    with st.expander("SQL", icon=":material/code:"):
        st.code(sql, language="sql")


def render_schema_context(chunks) -> None:
    """Show which schema sections informed the query."""
    with st.expander("Schema context", icon=":material/schema:"):
        for chunk in chunks:
            if isinstance(chunk, dict):
                title = str(chunk.get("title", "Schema section"))
                content = str(chunk.get("content", ""))
            else:
                title = str(chunk.title)
                content = str(chunk.content)

            st.markdown(f"**{title}**")
            preview = content[:400] + ("…" if len(content) > 400 else "")
            st.text(preview)
