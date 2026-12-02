import pandas as pd

from scripts.seed_database import CSV_TABLES, load_frame, map_dtype_to_sql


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
