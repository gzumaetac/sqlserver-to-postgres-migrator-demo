"""SQL Server to PostgreSQL data type mapper and DataFrame sanitizer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TypeMappingResult:
    """Result of mapping a single SQL Server column type to PostgreSQL."""

    source_type: str
    pg_ddl_type: str
    is_special_transformation: bool
    sqlalchemy_type: Any = None


def map_sqlserver_type(
    sql_type: str,
    precision: int | None = None,
    scale: int | None = None,
    max_length: int | None = None,
    with_sqlalchemy: bool = True,
) -> TypeMappingResult:
    """Map a SQL Server data type into its PostgreSQL equivalent.

    Marks non-trivial conversions (e.g., ``char`` -> ``VARCHAR``, ``nvarchar(max)`` -> ``TEXT``,
    ``uniqueidentifier`` -> ``UUID``, ``varbinary``/``image`` -> ``BYTEA``) so they can be audited.
    """
    src = str(sql_type).strip().lower()
    sa = _import_sqlalchemy_types() if with_sqlalchemy else None

    # 1. Text types
    if max_length == -1 and src in ("varchar", "nvarchar", "char", "nchar"):
        return TypeMappingResult(src, "TEXT", True, sa["Text"]() if sa else None)

    if src in ("char", "nchar"):
        length = max(1, (int(max_length) // 2) if src == "nchar" else int(max_length or 1))
        return TypeMappingResult(src, f"VARCHAR({length})", True, sa["String"](length=length) if sa else None)

    if src in ("varchar", "nvarchar"):
        length = max(1, (int(max_length) // 2) if src == "nvarchar" else int(max_length or 255))
        return TypeMappingResult(src, f"VARCHAR({length})", False, sa["String"](length=length) if sa else None)

    # 2. Numeric & boolean types
    if src in ("decimal", "numeric"):
        p = int(precision or 18)
        s = int(scale or 0)
        return TypeMappingResult(src, f"NUMERIC({p},{s})", False, sa["Numeric"](precision=p, scale=s) if sa else None)

    if src in ("money", "smallmoney"):
        return TypeMappingResult(src, "NUMERIC(19,4)", True, sa["Numeric"](precision=19, scale=4) if sa else None)

    if src == "bigint":
        return TypeMappingResult(src, "BIGINT", False, sa["BigInteger"]() if sa else None)
    if src == "int":
        return TypeMappingResult(src, "INTEGER", False, sa["Integer"]() if sa else None)
    if src in ("smallint", "tinyint"):
        return TypeMappingResult(src, "SMALLINT", False, sa["SmallInteger"]() if sa else None)
    if src == "bit":
        return TypeMappingResult(src, "BOOLEAN", True, sa["Boolean"]() if sa else None)
    if src in ("float", "real"):
        return TypeMappingResult(src, "DOUBLE PRECISION", False, sa["Float"]() if sa else None)

    # 3. Date & time types
    if src == "datetimeoffset":
        return TypeMappingResult(src, "TIMESTAMPTZ", False, sa["DateTime"](timezone=True) if sa else None)
    if src == "time":
        return TypeMappingResult(src, "TIME", False, sa["Time"]() if sa else None)
    if src in ("datetime", "datetime2", "smalldatetime"):
        return TypeMappingResult(src, "TIMESTAMP", False, sa["DateTime"]() if sa else None)
    if src == "date":
        return TypeMappingResult(src, "DATE", False, sa["Date"]() if sa else None)

    # 4. Special / proprietary SQL Server types
    if src == "uniqueidentifier":
        return TypeMappingResult(src, "UUID", True, sa["UUID"]() if sa else None)
    if src in ("binary", "varbinary", "image"):
        return TypeMappingResult(src, "BYTEA", True, sa["LargeBinary"]() if sa else None)
    if src in ("hierarchyid", "sql_variant", "xml", "ntext", "text"):
        return TypeMappingResult(src, "TEXT", True, sa["Text"]() if sa else None)
    if src == "sysname":
        return TypeMappingResult(src, "VARCHAR(128)", True, sa["String"](length=128) if sa else None)

    return TypeMappingResult(src, "TEXT", True, sa["Text"]() if sa else None)


def _import_sqlalchemy_types() -> dict[str, Any] | None:
    try:
        from sqlalchemy import (
            BigInteger,
            Boolean,
            Date,
            DateTime,
            Float,
            Integer,
            LargeBinary,
            Numeric,
            SmallInteger,
            String,
            Text,
            Time,
            UUID,
        )

        return {
            "BigInteger": BigInteger,
            "Boolean": Boolean,
            "Date": Date,
            "DateTime": DateTime,
            "Float": Float,
            "Integer": Integer,
            "LargeBinary": LargeBinary,
            "Numeric": Numeric,
            "SmallInteger": SmallInteger,
            "String": String,
            "Text": Text,
            "Time": Time,
            "UUID": UUID,
        }
    except ImportError:
        return None


def rtrim_preserving_null(value: Any) -> Any:
    """Right-trim strings while keeping SQL NULL/None intact."""
    if value is None:
        return None
    if isinstance(value, float) and value != value:  # NaN check without importing math/pandas
        return None
    if isinstance(value, str):
        return value.rstrip()
    return str(value).rstrip()


def normalize_dataframe(df: Any, sql_types: dict[str, str]) -> Any:
    """Convert BIT columns to nullable booleans and RTRIM text columns without clobbering NULLs."""
    text_types = {"char", "nchar", "varchar", "nvarchar", "text", "ntext", "uniqueidentifier"}
    for col in df.columns:
        src_type = sql_types.get(col)
        if src_type == "bit":
            df[col] = df[col].astype("boolean")
        elif src_type in text_types:
            df[col] = df[col].map(rtrim_preserving_null)
    return df
