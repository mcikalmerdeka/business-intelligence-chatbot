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
        r"SELECT E'\''; SELECT 2 AS hidden; --'",
        r"SELECT E'\\'; SELECT 2 AS hidden; --'",
    ],
)
def test_validate_rejects_escape_string_multi_statement(sql):
    with pytest.raises(UnsafeQueryError):
        validate_read_only(sql)


def test_validate_accepts_escape_string():
    validate_read_only(r"SELECT E'normal' AS note")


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
