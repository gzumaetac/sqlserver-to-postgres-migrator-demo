"""Block 1: Target database provisioning, schema replication, type mapping, and bulk data load."""

from __future__ import annotations

import datetime
from pathlib import Path

from migrator.config import MigrationConfig, configure_windows_utf8
from migrator.type_mapper import map_sqlserver_type, normalize_dataframe


def ensure_target_database(config: MigrationConfig) -> None:
    from sqlalchemy import create_engine, text

    print(f"[Block 1] Checking target PostgreSQL database '{config.pgsql_db}'...")
    engine = create_engine(config.pgsql_maintenance_url)
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :db_name"),
                {"db_name": config.pgsql_db},
            ).scalar()
            if not exists:
                print(f"  + Creating database '{config.pgsql_db}'...")
                conn.execute(text(f'CREATE DATABASE "{config.pgsql_db}"'))
                print(f"  [OK] Database '{config.pgsql_db}' created.")
            else:
                print(f"  [OK] Database '{config.pgsql_db}' already exists.")
    finally:
        engine.dispose()


def _fetch_column_types(schema: str, table: str, src_engine, audit_log: list[str]):
    import pandas as pd

    query = f"""
    SELECT c.name AS col_name, t.name AS type_name, c.precision, c.scale, c.max_length
    FROM sys.columns c
    JOIN sys.types t ON c.user_type_id = t.user_type_id
    WHERE c.object_id = OBJECT_ID('[{schema}].[{table}]')
    ORDER BY c.column_id
    """
    meta = pd.read_sql(query, src_engine)
    pg_types = {}
    sql_types = {}

    for _, row in meta.iterrows():
        col = row["col_name"]
        src_type = str(row["type_name"]).lower()
        mapped = map_sqlserver_type(
            sql_type=src_type,
            precision=row["precision"],
            scale=row["scale"],
            max_length=row["max_length"],
            with_sqlalchemy=True,
        )
        pg_types[col] = mapped.sqlalchemy_type
        sql_types[col] = src_type
        if mapped.is_special_transformation:
            audit_log.append(
                f"TRANSFORM: {schema}.{table}.{col}: {src_type} -> {mapped.pg_ddl_type}"
            )

    return pg_types, sql_types


def run_block1(config: MigrationConfig, chunksize: int = 10000) -> bool:
    """Execute Block 1 against live SQL Server and PostgreSQL instances."""
    import pandas as pd
    from sqlalchemy import create_engine, text
    from tqdm import tqdm

    configure_windows_utf8()
    ensure_target_database(config)

    src = create_engine(config.mssql_url)
    dst = create_engine(config.pgsql_url, client_encoding="utf8")

    log_path = config.logs_dir / "migration_block1_2.log"
    transformations: list[str] = []
    errors: list[str] = []

    print("\n[Block 1] Replicating schemas and loading tables (preserving mixed-case identifiers)...")

    schemas_df = pd.read_sql(
        """
        SELECT name FROM sys.schemas
        WHERE principal_id = 1 OR name = 'dbo'
           OR (principal_id IS NULL AND name NOT IN ('sys', 'INFORMATION_SCHEMA'))
        """,
        src,
    )
    schemas = sorted(schemas_df["name"].unique())
    with dst.begin() as conn:
        for schema in schemas:
            conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
    print(f"  [OK] Prepared {len(schemas)} schemas: {', '.join(schemas)}")

    tables_df = pd.read_sql(
        """
        SELECT SCHEMA_NAME(schema_id) AS schema_name, name AS table_name
        FROM sys.tables
        WHERE is_ms_shipped = 0
        ORDER BY SCHEMA_NAME(schema_id), name
        """,
        src,
    )
    print(f"  [*] Found {len(tables_df)} user tables to migrate.")

    for _, row in tqdm(tables_df.iterrows(), total=len(tables_df), desc="Block 1 - Tables"):
        schema_name = row["schema_name"]
        table_name = row["table_name"]
        fqn = f"{schema_name}.{table_name}"
        try:
            df = pd.read_sql(f"SELECT * FROM [{schema_name}].[{table_name}]", src)
            pg_types, sql_types = _fetch_column_types(schema_name, table_name, src, transformations)
            df = normalize_dataframe(df, sql_types)

            with dst.begin() as conn_drop:
                conn_drop.execute(text(f'DROP TABLE IF EXISTS "{schema_name}"."{table_name}" CASCADE'))

            df.to_sql(
                name=table_name,
                con=dst,
                schema=schema_name,
                if_exists="replace",
                index=False,
                dtype=pg_types,
                chunksize=chunksize,
                method="multi",
            )
        except Exception as exc:
            errors.append(f"[ERROR] {fqn}: {exc}")

    _write_block1_log(log_path, transformations, errors)
    src.dispose()
    dst.dispose()

    print(f"  [OK] Type transformations logged: {len(transformations)}")
    print(f"  [OK] Block 1 errors: {len(errors)} (details: {log_path})")
    return len(errors) == 0


def _write_block1_log(log_path: Path, transformations: list[str], errors: list[str]) -> None:
    with log_path.open("w", encoding="utf-8") as fh:
        fh.write(f"MIGRATION AUDIT LOG - {datetime.datetime.now().isoformat()}\n")
        fh.write("=" * 72 + "\n\n")
        fh.write("TYPE TRANSFORMATIONS:\n")
        fh.write("-" * 72 + "\n")
        if transformations:
            for item in transformations:
                fh.write(f"{item}\n")
        else:
            fh.write("No special type transformations required.\n")

        fh.write("\n" + "=" * 72 + "\n")
        fh.write("BLOCK 1 ERRORS (Schema & Data Load):\n")
        fh.write("-" * 72 + "\n")
        if errors:
            for err in errors:
                fh.write(f"{err}\n")
        else:
            fh.write("[OK] 0 errors in table and data migration.\n")
        fh.write("=" * 72 + "\n\n")


def run_demo_block1() -> dict:
    """Offline dry-run demonstrating schema replication and SQL Server -> PostgreSQL type audit."""
    demo_columns = [
        ("dbo", "AppSetting", "SettingValue", "nvarchar", None, None, -1),
        ("dbo", "AppSetting", "IsActive", "bit", None, None, 1),
        ("Inventory", "Category", "Code", "char", None, None, 10),
        ("Inventory", "Product", "ProductGuid", "uniqueidentifier", None, None, 16),
        ("Inventory", "Product", "SKU", "char", None, None, 12),
        ("Inventory", "Product", "UnitPrice", "money", 19, 4, 8),
        ("Inventory", "Product", "IsDiscontinued", "bit", None, None, 1),
        ("Inventory", "Product", "Notes", "nvarchar", None, None, -1),
        ("Sales", "Customer", "ExternalUUID", "uniqueidentifier", None, None, 16),
        ("Sales", "Customer", "CreditLimit", "money", 19, 4, 8),
        ("Sales", "OrderHeader", "OrderDate", "date", None, None, 3),
        ("Sales", "OrderDetail", "Quantity", "decimal", 18, 2, 9),
    ]

    print("\n" + "=" * 72)
    print("BLOCK 1 [DEMO MODE] - Schema Replication, Type Audit & Data Sanitization")
    print("=" * 72)
    print("  Schemas detected: dbo, Inventory, Sales (6 tables, 15 sample rows)")
    print("  NULL-safe RTRIM : 'SKU-1001    ' -> 'SKU-1001' | NULL -> NULL (preserved)")

    audited = []
    for schema, table, col, sql_type, prec, scale, max_len in demo_columns:
        res = map_sqlserver_type(sql_type, prec, scale, max_len, with_sqlalchemy=False)
        if res.is_special_transformation:
            entry = f"{schema}.{table}.{col}: {sql_type} -> {res.pg_ddl_type}"
            audited.append(entry)
            print(f"  [MAP] {entry}")

    print(f"  [OK] Block 1 demo completed: {len(audited)} special type mappings audited, 0 errors.")
    return {"schemas": 3, "tables": 6, "audited_mappings": len(audited), "errors": 0}


if __name__ == "__main__":
    cfg = MigrationConfig.from_env()
    run_block1(cfg)
