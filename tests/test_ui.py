from datetime import date
from decimal import Decimal

import pandas as pd

from bi_chatbot.database import QueryResult
from bi_chatbot.ui import chart_spec, escape_currency, result_dataframe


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


def test_result_dataframe_handles_duplicate_columns():
    result = QueryResult(
        columns=("id", "id"),
        rows=((1, 2),),
        row_count=1,
        truncated=False,
        duration_ms=5,
    )
    frame = result_dataframe(result)
    assert list(frame.columns) == ["id", "id_1"]


def test_escape_currency_prevents_latex_parsing():
    text = "**$3,468,268.62 in 2003** and **$4,578,386.04 in 2004**"
    escaped = escape_currency(text)
    assert escaped == (
        r"**\$3,468,268.62 in 2003** and **\$4,578,386.04 in 2004**"
    )
    assert escape_currency(r"\$5") == r"\$5"
