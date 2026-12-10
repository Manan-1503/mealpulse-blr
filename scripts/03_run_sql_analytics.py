import os
import sqlite3
import pandas as pd

DB_PATH = os.path.join("data", "processed", "mealpulse.db")
SQL_PATH = os.path.join("sql", "02_analytics_queries.sql")
RESULTS_DIR = os.path.join("data", "processed", "sql_results")
BI_DIR = os.path.join("data", "processed", "powerbi_exports")

pd.set_option("display.max_columns", None)
pd.set_option("display.width", 180)
pd.set_option("display.expand_frame_repr", False)


def parse_named_queries(sql_path):
    """Splits a multi-query .sql file into a dict using '-- QUERY: <name>' headers."""
    with open(sql_path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    queries = {}
    current_name = None
    buffer = []

    for line in lines:
        if line.strip().startswith("-- QUERY:"):
            if current_name and buffer:
                queries[current_name] = "\n".join(buffer).strip()
            current_name = line.split(":", 1)[1].strip()
            buffer = []
        else:
            buffer.append(line)

    if current_name and buffer:
        queries[current_name] = "\n".join(buffer).strip()

    return queries


def run_analytics_queries():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    os.makedirs(BI_DIR, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    queries = parse_named_queries(SQL_PATH)

    print("=" * 95)
    print("MEALPULSE BLR — PHASE 3 SQL DIAGNOSTICS REPORT")
    print("=" * 95)

    for name, sql in queries.items():
        df = pd.read_sql_query(sql, conn)
        out_csv = os.path.join(RESULTS_DIR, f"{name}.csv")
        df.to_csv(out_csv, index=False)

        print(f"\n>>> {name.upper()}")
        print("-" * 95)
        print(df.to_string(index=False))

    # Also export clean base tables so Power BI Desktop can build a live Star Schema
    base_tables = [
        "kitchens",
        "zone_routes",
        "hourly_weather",
        "users",
        "orders",
        "daily_kitchen_ops",
    ]
    for tbl in base_tables:
        pd.read_sql_query(f"SELECT * FROM {tbl};", conn).to_csv(
            os.path.join(BI_DIR, f"{tbl}.csv"), index=False
        )

    # Copy funnel summary into BI folder (much faster in Power BI than 150k raw click rows)
    funnel_df = pd.read_csv(os.path.join(RESULTS_DIR, "05_product_funnel_conversion.csv"))
    funnel_df.to_csv(os.path.join(BI_DIR, "funnel_summary.csv"), index=False)

    conn.close()
    print("\n" + "=" * 95)
    print(f"Saved 7 SQL insight tables to: {RESULTS_DIR}")
    print(f"Saved Power BI model CSVs to : {BI_DIR}")
    print("Phase 3 complete!")
    print("=" * 95)


if __name__ == "__main__":
    run_analytics_queries()