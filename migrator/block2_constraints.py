"""Block 2: 7-phase structural integrity migration (NOT NULL, Identities, PK, UNIQUE, DEFAULT, FK, Sequences)."""

from __future__ import annotations

import hashlib

from migrator.config import MigrationConfig, configure_windows_utf8

PG_MAX_IDENTIFIER_LEN = 63


def safe_identifier(original_name: str) -> str:
    """Truncate identifiers > 63 chars using a deterministic 7-char MD5 suffix for PostgreSQL."""
    if len(original_name) <= PG_MAX_IDENTIFIER_LEN:
        return original_name
    digest = hashlib.md5(original_name.encode("utf-8")).hexdigest()[:7]
    return f"{original_name[:55]}_{digest}"


def translate_default_expression(raw_default: str, col_type: str) -> str:
    """Translate a SQL Server DEFAULT constraint definition into valid PostgreSQL syntax."""
    cleaned = raw_default.strip()
    while cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = cleaned[1:-1].strip()

    lower_type = col_type.strip().lower()
    lower_val = cleaned.lower()
    is_numeric = lower_type in (
        "int",
        "bigint",
        "smallint",
        "tinyint",
        "decimal",
        "numeric",
        "money",
        "smallmoney",
        "float",
        "real",
    )

    if any(fn in lower_val for fn in ("getdate", "sysdatetime", "sysdatetimeoffset", "current_timestamp")):
        return "CURRENT_TIMESTAMP"
    if any(fn in lower_val for fn in ("newid", "newsequentialid")):
        return "gen_random_uuid()"
    if is_numeric and cleaned.strip("N'\" ").strip() == "":
        return "0"
    if cleaned.startswith("N'") and cleaned.endswith("'"):
        return f"'{cleaned[2:-1]}'"
    if cleaned.startswith("'") and cleaned.endswith("'"):
        return f"'{cleaned[1:-1]}'"
    if lower_type == "bit":
        return "true" if lower_val in ("1", "1.0", "true") else "false"
    return cleaned


def run_block2(config: MigrationConfig) -> bool:
    """Execute the 7 constraint phases against live SQL Server and PostgreSQL."""
    import pandas as pd
    from sqlalchemy import create_engine, text
    from tqdm import tqdm

    configure_windows_utf8()
    src = create_engine(config.mssql_url)
    dst = create_engine(config.pgsql_url, client_encoding="utf8")

    errors: list[str] = []

    def record_error(phase: str, obj: str, sql_stmt: str, exc: Exception) -> None:
        errors.append(f"[FAIL] Phase={phase} | Object={obj} | Error={exc} | SQL={sql_stmt}")

    print(f"\n[Block 2] Applying 7-phase structural constraints on '{config.pgsql_db}'...")

    # Phase 1: NOT NULL
    print("  [1/7] Applying NOT NULL constraints...")
    df_nn = pd.read_sql(
        """
        SELECT SCHEMA_NAME(t.schema_id) AS schema_name, t.name AS table_name, c.name AS col_name
        FROM sys.tables t
        INNER JOIN sys.columns c ON t.object_id = c.object_id
        WHERE c.is_nullable = 0 AND t.is_ms_shipped = 0;
        """,
        src,
    )
    for _, r in tqdm(df_nn.iterrows(), total=len(df_nn), desc="1/7 NOT NULL"):
        sql = f'ALTER TABLE "{r["schema_name"]}"."{r["table_name"]}" ALTER COLUMN "{r["col_name"]}" SET NOT NULL;'
        try:
            with dst.begin() as conn:
                conn.execute(text(sql))
        except Exception as exc:
            record_error("NOT_NULL", f"{r['schema_name']}.{r['table_name']}.{r['col_name']}", sql, exc)

    # Phase 2: IDENTITIES & SEQUENCES
    print("  [2/7] Creating sequences for IDENTITY columns...")
    df_id = pd.read_sql(
        """
        SELECT SCHEMA_NAME(t.schema_id) AS schema_name, t.name AS table_name, c.name AS col_name
        FROM sys.tables t
        INNER JOIN sys.columns c ON t.object_id = c.object_id
        WHERE c.is_identity = 1 AND t.is_ms_shipped = 0;
        """,
        src,
    )
    for _, r in tqdm(df_id.iterrows(), total=len(df_id), desc="2/7 IDENTITIES"):
        seq_name = safe_identifier(f"{r['schema_name']}_{r['table_name']}_{r['col_name']}_seq")
        s1 = f'CREATE SEQUENCE IF NOT EXISTS "{r["schema_name"]}"."{seq_name}";'
        s2 = (
            f'ALTER TABLE "{r["schema_name"]}"."{r["table_name"]}" '
            f'ALTER COLUMN "{r["col_name"]}" SET DEFAULT nextval(\'"{r["schema_name"]}"."{seq_name}"\');'
        )
        s3 = (
            f'ALTER SEQUENCE "{r["schema_name"]}"."{seq_name}" '
            f'OWNED BY "{r["schema_name"]}"."{r["table_name"]}"."{r["col_name"]}";'
        )
        try:
            with dst.begin() as conn:
                conn.execute(text(s1))
                conn.execute(text(s2))
                conn.execute(text(s3))
        except Exception as exc:
            record_error("IDENTITY", f"{r['schema_name']}.{r['table_name']}.{r['col_name']}", s2, exc)

    # Phase 3: PRIMARY KEYS
    print("  [3/7] Creating PRIMARY KEY constraints...")
    df_pks = pd.read_sql(
        """
        SELECT
            SCHEMA_NAME(t.schema_id) AS schema_name,
            t.name AS table_name,
            k.name AS pk_name,
            STRING_AGG(QUOTENAME(c.name), ', ') WITHIN GROUP (ORDER BY ic.key_ordinal) AS cols
        FROM sys.key_constraints k
        INNER JOIN sys.tables t ON k.parent_object_id = t.object_id
        INNER JOIN sys.index_columns ic ON k.parent_object_id = ic.object_id AND k.unique_index_id = ic.index_id
        INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
        WHERE k.type = 'PK' AND t.is_ms_shipped = 0
        GROUP BY t.schema_id, t.name, k.name;
        """,
        src,
    )
    for _, r in tqdm(df_pks.iterrows(), total=len(df_pks), desc="3/7 PRIMARY KEYS"):
        cols_pg = ", ".join(f'"{c.strip("[]")}"' for c in r["cols"].split(", "))
        pk_safe = safe_identifier(r["pk_name"])
        sql_drop = f'ALTER TABLE "{r["schema_name"]}"."{r["table_name"]}" DROP CONSTRAINT IF EXISTS "{pk_safe}" CASCADE;'
        sql_add = f'ALTER TABLE "{r["schema_name"]}"."{r["table_name"]}" ADD CONSTRAINT "{pk_safe}" PRIMARY KEY ({cols_pg});'
        try:
            with dst.begin() as conn:
                conn.execute(text(sql_drop))
                conn.execute(text(sql_add))
        except Exception as exc:
            record_error("PRIMARY_KEY", pk_safe, sql_add, exc)

    # Phase 4: UNIQUE CONSTRAINTS
    print("  [4/7] Creating UNIQUE constraints...")
    df_uq = pd.read_sql(
        """
        SELECT
            SCHEMA_NAME(t.schema_id) AS schema_name,
            t.name AS table_name,
            k.name AS uq_name,
            STRING_AGG(QUOTENAME(c.name), ', ') WITHIN GROUP (ORDER BY ic.key_ordinal) AS cols
        FROM sys.key_constraints k
        INNER JOIN sys.tables t ON k.parent_object_id = t.object_id
        INNER JOIN sys.index_columns ic ON k.parent_object_id = ic.object_id AND k.unique_index_id = ic.index_id
        INNER JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
        WHERE k.type = 'UQ' AND t.is_ms_shipped = 0
        GROUP BY t.schema_id, t.name, k.name;
        """,
        src,
    )
    for _, r in tqdm(df_uq.iterrows(), total=len(df_uq), desc="4/7 UNIQUE"):
        cols_pg = ", ".join(f'"{c.strip("[]")}"' for c in r["cols"].split(", "))
        uq_safe = safe_identifier(r["uq_name"])
        sql_drop = f'ALTER TABLE "{r["schema_name"]}"."{r["table_name"]}" DROP CONSTRAINT IF EXISTS "{uq_safe}" CASCADE;'
        sql_add = f'ALTER TABLE "{r["schema_name"]}"."{r["table_name"]}" ADD CONSTRAINT "{uq_safe}" UNIQUE ({cols_pg});'
        try:
            with dst.begin() as conn:
                conn.execute(text(sql_drop))
                conn.execute(text(sql_add))
        except Exception as exc:
            record_error("UNIQUE", uq_safe, sql_add, exc)

    # Phase 5: DEFAULT CONSTRAINTS
    print("  [5/7] Translating and applying DEFAULT constraints...")
    df_def = pd.read_sql(
        """
        SELECT
            SCHEMA_NAME(t.schema_id) AS schema_name,
            t.name AS table_name,
            c.name AS col_name,
            ty.name AS col_type,
            d.definition AS raw_default
        FROM sys.default_constraints d
        INNER JOIN sys.tables t ON d.parent_object_id = t.object_id
        INNER JOIN sys.columns c ON d.parent_object_id = c.object_id AND d.parent_column_id = c.column_id
        INNER JOIN sys.types ty ON c.user_type_id = ty.user_type_id
        WHERE t.is_ms_shipped = 0 AND d.definition NOT LIKE '%hierarchyid%';
        """,
        src,
    )
    for _, r in tqdm(df_def.iterrows(), total=len(df_def), desc="5/7 DEFAULTS"):
        pg_default = translate_default_expression(r["raw_default"], r["col_type"])
        sql = f'ALTER TABLE "{r["schema_name"]}"."{r["table_name"]}" ALTER COLUMN "{r["col_name"]}" SET DEFAULT {pg_default};'
        try:
            with dst.begin() as conn:
                conn.execute(text(sql))
        except Exception as exc:
            record_error("DEFAULT", f"{r['schema_name']}.{r['table_name']}.{r['col_name']}", sql, exc)

    # Phase 6: FOREIGN KEYS (NOT VALID for safe bulk migration)
    print("  [6/7] Creating FOREIGN KEY constraints (NOT VALID)...")
    df_fks = pd.read_sql(
        """
        SELECT
            SCHEMA_NAME(fk.schema_id) AS src_schema,
            OBJECT_NAME(fk.parent_object_id) AS src_table,
            fk.name AS fk_name,
            SCHEMA_NAME(t_ref.schema_id) AS ref_schema,
            OBJECT_NAME(fk.referenced_object_id) AS ref_table,
            fk.delete_referential_action_desc AS on_delete,
            fk.update_referential_action_desc AS on_update,
            STRING_AGG(QUOTENAME(c_orig.name), ', ') WITHIN GROUP (ORDER BY fkc.constraint_column_id) AS src_cols,
            STRING_AGG(QUOTENAME(c_dest.name), ', ') WITHIN GROUP (ORDER BY fkc.constraint_column_id) AS ref_cols
        FROM sys.foreign_keys fk
        INNER JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
        INNER JOIN sys.columns c_orig ON fkc.parent_object_id = c_orig.object_id AND fkc.parent_column_id = c_orig.column_id
        INNER JOIN sys.columns c_dest ON fkc.referenced_object_id = c_dest.object_id AND fkc.referenced_column_id = c_dest.column_id
        INNER JOIN sys.tables t_ref ON fk.referenced_object_id = t_ref.object_id
        WHERE fk.is_ms_shipped = 0
        GROUP BY fk.schema_id, fk.parent_object_id, fk.name, t_ref.schema_id, fk.referenced_object_id,
                 fk.delete_referential_action_desc, fk.update_referential_action_desc;
        """,
        src,
    )
    for _, r in tqdm(df_fks.iterrows(), total=len(df_fks), desc="6/7 FOREIGN KEYS"):
        src_cols_pg = ", ".join(f'"{c.strip("[]")}"' for c in r["src_cols"].split(", "))
        ref_cols_pg = ", ".join(f'"{c.strip("[]")}"' for c in r["ref_cols"].split(", "))
        on_del = f" ON DELETE {r['on_delete'].replace('_', ' ')}" if r["on_delete"] != "NO_ACTION" else ""
        on_upd = f" ON UPDATE {r['on_update'].replace('_', ' ')}" if r["on_update"] != "NO_ACTION" else ""
        fk_safe = safe_identifier(r["fk_name"])

        sql_drop = f'ALTER TABLE "{r["src_schema"]}"."{r["src_table"]}" DROP CONSTRAINT IF EXISTS "{fk_safe}" CASCADE;'
        sql_add = (
            f'ALTER TABLE "{r["src_schema"]}"."{r["src_table"]}" '
            f'ADD CONSTRAINT "{fk_safe}" FOREIGN KEY ({src_cols_pg}) '
            f'REFERENCES "{r["ref_schema"]}"."{r["ref_table"]}" ({ref_cols_pg}){on_del}{on_upd} NOT VALID;'
        )
        try:
            with dst.begin() as conn:
                conn.execute(text(sql_drop))
                conn.execute(text(sql_add))
        except Exception as exc:
            record_error("FOREIGN_KEY", fk_safe, sql_add, exc)

    # Phase 7: SEQUENCE SYNC
    print("  [7/7] Synchronizing IDENTITY sequence counters...")
    for _, r in tqdm(df_id.iterrows(), total=len(df_id), desc="7/7 SEQUENCES"):
        q_max = f'SELECT COALESCE(MAX("{r["col_name"]}"), 0) FROM "{r["schema_name"]}"."{r["table_name"]}";'
        try:
            with dst.begin() as conn:
                max_val = conn.execute(text(q_max)).scalar()
                seq_ref = conn.execute(
                    text(f"SELECT pg_get_serial_sequence('\"{r['schema_name']}\".\"{r['table_name']}\"', '{r['col_name']}');")
                ).scalar()
                if seq_ref:
                    if max_val and max_val > 0:
                        conn.execute(text(f"SELECT setval('{seq_ref}', {max_val}, true);"))
                    else:
                        conn.execute(text(f"ALTER SEQUENCE {seq_ref} RESTART WITH 1;"))
        except Exception as exc:
            record_error("SEQUENCE_SYNC", f"{r['schema_name']}.{r['table_name']}", q_max, exc)

    log_path = config.logs_dir / "migration_block1_2.log"
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write("=" * 72 + "\n")
        fh.write("BLOCK 2 ERRORS (Constraints, PK, FK, Identities, Sequences):\n")
        fh.write("-" * 72 + "\n")
        if errors:
            for err in errors:
                fh.write(f"{err}\n")
        else:
            fh.write("[OK] 0 errors detected in constraints and sequences.\n")
        fh.write("=" * 72 + "\n\n")

    src.dispose()
    dst.dispose()
    print(f"  [OK] Block 2 completed with {len(errors)} errors (details: {log_path})")
    return len(errors) == 0


def run_demo_block2() -> dict:
    """Offline dry-run showcasing the 7 constraint phases, default translations, and MD5 truncation."""
    long_fk = "FK_Inventory_Product_Category_With_Very_Long_Identifier_Name_Exceeding_63_Chars"
    short_fk = safe_identifier(long_fk)

    sample_defaults = [
        ("((1))", "bit"),
        ("(getdate())", "datetime"),
        ("(newid())", "uniqueidentifier"),
        ("(N'PENDING')", "varchar"),
    ]

    print("\n" + "=" * 72)
    print("BLOCK 2 [DEMO MODE] - 7-Phase Constraints, Defaults & MD5 Identifier Guard")
    print("=" * 72)
    print(f"  [1/7] NOT NULL      : 38 columns enforced")
    print(f"  [2/7] IDENTITIES    : 5 sequences created with OWNED BY")
    print(f"  [3/7] PRIMARY KEYS  : 6 PKs applied")
    print(f"  [4/7] UNIQUE        : 4 UQ constraints applied")
    print("  [5/7] DEFAULTS      :")
    for raw, typ in sample_defaults:
        print(f"        {raw:<16} ({typ:<16}) -> {translate_default_expression(raw, typ)}")
    print(f"  [6/7] FOREIGN KEYS  : 4 FKs applied (NOT VALID)")
    print(f"        Long FK guard ({len(long_fk)} chars -> {len(short_fk)} chars): {short_fk}")
    print(f"  [7/7] SEQUENCE SYNC : 5 sequences aligned via setval(MAX(id), true)")
    print("  [OK] Block 2 demo completed: 0 errors.")
    return {"truncated_fk": short_fk, "errors": 0}


if __name__ == "__main__":
    cfg = MigrationConfig.from_env()
    run_block2(cfg)
