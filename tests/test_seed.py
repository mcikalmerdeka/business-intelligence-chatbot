import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from scripts.seed_database import (
    CSV_TABLES,
    load_frame,
    map_dtype_to_sql,
    parse_dates,
)


def test_map_dtype_to_sql():
    assert map_dtype_to_sql(pd.Series([1]).dtype) == "INT"
    assert map_dtype_to_sql(pd.Series([1.5]).dtype) == "FLOAT"
    assert map_dtype_to_sql(pd.Series([True]).dtype) == "BOOLEAN"
    assert map_dtype_to_sql(pd.Series(pd.to_datetime(["2024-01-01"])).dtype) == "TIMESTAMP"
    assert map_dtype_to_sql(pd.Series(["a"]).dtype) == "VARCHAR(255)"


def test_csv_tables_cover_all_datasets():
    assert {key: {table for table, _, _ in tables} for key, tables in CSV_TABLES.items()} == {
        "sales": {"sales"},
        "olist": {
            "customers",
            "geolocation",
            "order_items",
            "order_payments",
            "order_reviews",
            "orders",
            "products",
            "sellers",
        },
        "wrs": {
            "facilities",
            "insurance_plans",
            "patients",
            "providers",
            "appointments",
            "diagnoses",
            "prescriptions",
            "lab_results",
        },
    }


def test_load_frame_drops_product_index(tmp_path):
    path = tmp_path / "product_dataset.csv"
    path.write_text(
        ",product_id,product_category\n0,p1,toys\n",
        encoding="utf-8",
    )
    frame = load_frame(path, drop_index=True)
    assert "product_id" in frame.columns
    assert "Unnamed: 0" not in frame.columns


def test_parse_dates_sales_orderdate():
    frame = pd.DataFrame({"ORDERDATE": ["2/24/2003 0:00", "1/1/2004 0:00"]})
    parsed = parse_dates(frame, "sales", "sales")
    assert str(parsed["ORDERDATE"].dtype).startswith("datetime64")


def test_parse_dates_wrs_date_only():
    frame = pd.DataFrame({"date_of_birth": ["1939-05-13"]})
    parsed = parse_dates(frame, "wrs", "patients")
    assert parsed["date_of_birth"].iloc[0] == date(1939, 5, 13)


def test_seed_module_help_runs():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "scripts.seed_database", "--help"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0
    assert "usage" in result.stdout.lower()
