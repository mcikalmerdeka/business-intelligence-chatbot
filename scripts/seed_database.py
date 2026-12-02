"""Seed the Neon PostgreSQL database from the local CSV datasets.

Usage:
    python -m scripts.seed_database --dataset all
    python -m scripts.seed_database --dataset olist --recreate
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values

from bi_chatbot.config import DATASETS, get_secret

CSV_TABLES: dict[str, tuple[tuple[str, str, bool], ...]] = {
    "sales": (("sales", "sales_data_sample.csv", False),),
    "olist": (
        ("customers", "customers_dataset.csv", False),
        ("geolocation", "geolocation_dataset.csv", False),
        ("order_items", "order_items_dataset.csv", False),
        ("order_payments", "order_payments_dataset.csv", False),
        ("order_reviews", "order_reviews_dataset.csv", False),
        ("orders", "orders_dataset.csv", False),
        ("products", "product_dataset.csv", True),
        ("sellers", "sellers_dataset.csv", False),
    ),
    "wrs": (
        ("facilities", "facilities.csv", False),
        ("insurance_plans", "insurance_plans.csv", False),
        ("patients", "patients.csv", False),
        ("providers", "providers.csv", False),
        ("appointments", "appointments.csv", False),
        ("diagnoses", "diagnoses.csv", False),
        ("prescriptions", "prescriptions.csv", False),
        ("lab_results", "lab_results.csv", False),
    ),
}

DATE_COLUMNS: dict[str, dict[str, dict[str, str]]] = {
    "sales": {
        "sales": {"ORDERDATE": "timestamp"},
    },
    "olist": {
        "orders": {
            "order_purchase_timestamp": "timestamp",
            "order_approved_at": "timestamp",
            "order_delivered_carrier_date": "timestamp",
            "order_delivered_customer_date": "timestamp",
            "order_estimated_delivery_date": "timestamp",
        },
        "order_items": {"shipping_limit_date": "timestamp"},
        "order_reviews": {
            "review_creation_date": "timestamp",
            "review_answer_timestamp": "timestamp",
        },
    },
    "wrs": {
        "appointments": {
            "appointment_date": "date",
            "checked_in_time": "timestamp",
            "checked_out_time": "timestamp",
            "created_date": "timestamp",
        },
        "diagnoses": {"onset_date": "date", "created_date": "timestamp"},
        "facilities": {"created_date": "timestamp"},
        "insurance_plans": {"created_date": "timestamp"},
        "lab_results": {
            "collection_date": "timestamp",
            "result_date": "timestamp",
            "created_date": "timestamp",
        },
        "patients": {"date_of_birth": "date", "registration_date": "timestamp"},
        "prescriptions": {
            "prescription_date": "date",
            "start_date": "date",
            "end_date": "date",
            "created_date": "timestamp",
        },
        "providers": {"hire_date": "date", "created_date": "timestamp"},
    },
}


def map_dtype_to_sql(dtype) -> str:
    """Map a pandas dtype to a PostgreSQL column type."""
    if pd.api.types.is_bool_dtype(dtype):
        return "BOOLEAN"
    if pd.api.types.is_integer_dtype(dtype):
        return "INT"
    if pd.api.types.is_float_dtype(dtype):
        return "FLOAT"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "TIMESTAMP"
    return "VARCHAR(255)"


def load_frame(
    path: Path,
    *,
    drop_index: bool = False,
    encoding: str = "utf-8",
) -> pd.DataFrame:
    """Read one CSV and optionally discard a saved pandas index column."""
    return pd.read_csv(
        path,
        index_col=0 if drop_index else None,
        encoding=encoding,
        low_memory=False,
    )


def parse_dates(frame: pd.DataFrame, dataset_key: str, table: str) -> pd.DataFrame:
    """Parse the known date and timestamp columns for one table."""
    column_types = DATE_COLUMNS.get(dataset_key, {}).get(table, {})
    for column, kind in column_types.items():
        if column not in frame.columns:
            continue
        parsed = pd.to_datetime(frame[column], errors="coerce")
        frame[column] = parsed.dt.date if kind == "date" else parsed
    return frame


def _table_exists(cursor, schema: str, table: str) -> bool:
    cursor.execute(
        """
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = %s AND table_name = %s
        """,
        (schema, table),
    )
    return cursor.fetchone() is not None


def _sql_type(column: str, dtype, date_types: dict[str, str]) -> str:
    kind = date_types.get(column)
    if kind == "date":
        return "DATE"
    if kind == "timestamp":
        return "TIMESTAMP"
    return map_dtype_to_sql(dtype)


def _create_table(
    cursor,
    schema: str,
    table: str,
    frame: pd.DataFrame,
    date_types: dict[str, str] | None = None,
) -> None:
    date_types = date_types or {}
    column_defs = ", ".join(
        f"{column} {_sql_type(column, dtype, date_types)}"
        for column, dtype in zip(frame.columns, frame.dtypes)
    )
    cursor.execute(f"CREATE TABLE {schema}.{table} ({column_defs})")


def seed_dataset(cursor, dataset_key: str, *, recreate: bool) -> None:
    """Create and populate the tables for one dataset."""
    spec = DATASETS[dataset_key]
    base_path = spec.schema_path.parent
    schema = spec.schema_prefix

    cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")

    for table, filename, drop_index in CSV_TABLES[dataset_key]:
        path = base_path / filename
        if not path.exists():
            raise FileNotFoundError(f"Missing dataset file: {path}")

        encoding = "ISO-8859-1" if dataset_key == "sales" else "utf-8"
        frame = load_frame(path, drop_index=drop_index, encoding=encoding)
        frame = parse_dates(frame, dataset_key, table)
        frame = frame.where(pd.notnull(frame), None)
        date_types = DATE_COLUMNS.get(dataset_key, {}).get(table, {})

        if recreate:
            cursor.execute(f"DROP TABLE IF EXISTS {schema}.{table}")
            _create_table(cursor, schema, table, frame, date_types)
        elif not _table_exists(cursor, schema, table):
            _create_table(cursor, schema, table, frame, date_types)
        else:
            print(f"Skipping {schema}.{table}: table already exists.")
            continue

        rows = [tuple(row) for _, row in frame.iterrows()]
        execute_values(
            cursor,
            f"INSERT INTO {schema}.{table} VALUES %s",
            rows,
            page_size=10000,
        )
        print(f"Inserted {len(rows)} rows into {schema}.{table}.")

    cursor.connection.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        choices=["sales", "olist", "wrs", "all"],
        default="all",
        help="Dataset to seed (default: all).",
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Drop and recreate existing tables before inserting.",
    )
    args = parser.parse_args()

    load_dotenv()
    dsn = get_secret("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1

    dataset_keys = list(CSV_TABLES) if args.dataset == "all" else [args.dataset]

    connection = None
    try:
        connection = psycopg2.connect(dsn)
        with connection.cursor() as cursor:
            for key in dataset_keys:
                print(f"Seeding {DATASETS[key].label}...")
                seed_dataset(cursor, key, recreate=args.recreate)
        print("Seeding complete.")
        return 0
    except (psycopg2.Error, OSError) as exc:
        if connection is not None:
            connection.rollback()
        print(f"Seeding failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
