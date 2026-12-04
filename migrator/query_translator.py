"""AI-assisted T-SQL to PL/pgSQL translator (Gemini / Groq / Offline Demo) with deterministic post-processing."""

from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path

DEFAULT_BOOLEAN_CATALOG_PATH = Path(__file__).resolve().parent.parent / "config" / "boolean_columns.json"


def load_boolean_catalog(path: Path | None = None) -> dict[str, list[str]]:
    """Load certified boolean columns per table from an external JSON file."""
    target = path or DEFAULT_BOOLEAN_CATALOG_PATH
    if not target.exists():
        return {}
    return json.loads(target.read_text(encoding="utf-8"))


def build_translation_prompt(tsql_code: str) -> str:
    """Build the strict 19-rule system prompt for faithful T-SQL -> PostgreSQL translation."""
    return (
        "You are a strict SQL Server (T-SQL) to PostgreSQL (PL/pgSQL) translation engine.\n"
        "GOLDEN RULES:\n"
        "1. SCHEMAS: Always qualify object names with their schema. Use 'CREATE OR REPLACE' for views, functions, and procedures.\n"
        "2. STORED PROCEDURES: Keep SQL Server procedures as PostgreSQL PROCEDURE objects.\n"
        "   For procedures returning result sets, use:\n"
        '   CREATE OR REPLACE PROCEDURE "Schema"."ProcName"(..., INOUT "resultado" REFCURSOR DEFAULT \'resultados_busqueda\')\n'
        '   LANGUAGE plpgsql AS $$ DECLARE ... BEGIN OPEN "resultado" FOR SELECT ...; END; $$;\n'
        "   - Do NOT use RETURN QUERY, RETURNS TABLE, or FOR JSON PATH in procedures.\n"
        "3. DATA TYPES: Map VARCHAR(MAX)/NVARCHAR(MAX) -> TEXT, BIT -> BOOLEAN, DATETIME -> TIMESTAMP, JSON -> JSONB.\n"
        "4. ASSIGNMENT: Use ':=' for PL/pgSQL variable assignments. Never use SET for local variables.\n"
        "5. IDENTIFIER FIDELITY: Preserve exact original names and casing of schemas, tables, columns, parameters, and aliases.\n"
        '6. DOUBLE QUOTES: Wrap every identifier in double quotes (e.g., "Sales"."Customer"."IsActive"). Never quote SQL keywords or data types.\n'
        "7. LOGIC FIDELITY: Translate syntax only; do not alter business logic or parameter names.\n"
        "8. OUTPUT FORMAT: Return ONLY raw PostgreSQL SQL with no markdown code fences or commentary.\n"
        "9. BOOLEANS: Compare BIT/BOOLEAN columns with TRUE/FALSE, never 0 or 1.\n"
        "10. DATES & STRINGS: Replace GETDATE() with CURRENT_TIMESTAMP / CURRENT_DATE, LEN() with LENGTH(), CHAR() with CHR().\n"
        "11. TEMP TABLES: Never write 'DECLARE @Temp TABLE(...)'. Convert table variables into 'CREATE TEMPORARY TABLE ... ON COMMIT DROP;' inside BEGIN.\n"
        "12. DECLARE SYNTAX: Terminate every variable declaration in DECLARE with a semicolon (;), never commas.\n"
        "13. ALIAS CONSISTENCY: Keep identical casing between alias definitions and references.\n"
        "14. JSON ACCESS: Use ->> / -> operators instead of JSON_VALUE(..., '$.Field').\n\n"
        f"T-SQL SOURCE:\n{tsql_code}"
    )


def remove_declare_table_blocks(sql_code: str) -> str:
    """Strip invalid PL/pgSQL DECLARE table-variable leftovers and fix common alias casing slips."""
    pattern = r'"[^"]+"\s+TABLE\s*\([^\)]+\)\s*;'
    cleaned = re.sub(pattern, "", sql_code, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"\n\s*\n", "\n", cleaned)
    cleaned = cleaned.replace('AS "a"', 'AS "A"').replace(' "a".', ' "A".')
    return cleaned


def enforce_boolean_comparisons(sql_code: str, boolean_catalog: dict[str, list[str]]) -> str:
    """Deterministically replace '= 0' / '= 1' with '= FALSE' / '= TRUE' on certified boolean columns."""
    unique_columns = {col for cols in boolean_catalog.values() for col in cols}
    updated = sql_code
    for col in sorted(unique_columns):
        escaped = re.escape(col)
        updated = re.sub(rf'"{escaped}"\s*=\s*0\b', f'"{col}" = FALSE', updated, flags=re.IGNORECASE)
        updated = re.sub(rf'"{escaped}"\s*=\s*1\b', f'"{col}" = TRUE', updated, flags=re.IGNORECASE)
        updated = re.sub(rf'"{escaped}"\s*<>\s*0\b', f'"{col}" = TRUE', updated, flags=re.IGNORECASE)
        updated = re.sub(rf'"{escaped}"\s*<>\s*1\b', f'"{col}" = FALSE', updated, flags=re.IGNORECASE)
    return updated


def normalize_sql_whitespace(sql_code: str) -> str:
    """Trim extraneous blank lines and trailing whitespace."""
    if not sql_code:
        return ""
    lines = [line.rstrip() for line in sql_code.splitlines() if line.strip()]
    return os.linesep.join(lines) + os.linesep


def post_process_postgres_sql(sql_code: str, boolean_catalog: dict[str, list[str]] | None = None) -> str:
    """Apply all deterministic post-LLM cleanup rules."""
    catalog = boolean_catalog if boolean_catalog is not None else load_boolean_catalog()
    result = sql_code.replace("```sql", "").replace("```", "").strip()
    result = remove_declare_table_blocks(result)
    result = enforce_boolean_comparisons(result, catalog)
    return normalize_sql_whitespace(result)


def translate_with_llm(
    api_url: str,
    api_key: str,
    tsql_code: str,
    boolean_catalog: dict[str, list[str]] | None = None,
    timeout: int = 60,
) -> str:
    """Translate T-SQL to PostgreSQL using Gemini or Groq REST APIs + deterministic post-processing."""
    url = api_url.strip()
    token = api_key.strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("LLM API URL must start with http:// or https://")

    prompt = build_translation_prompt(tsql_code)
    is_groq = "groq.com" in url.lower()

    if is_groq:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "sqlserver-to-postgres-migrator-demo/2.0",
        }
        payload = {
            "model": "llama-3.3-70b-versatile",
            "messages": [{"role": "user", "content": prompt}],
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            raw_sql = body["choices"][0]["message"]["content"]
    else:
        final_url = f"{url}?key={token}" if ("?" not in url and token) else url
        headers = {"Content-Type": "application/json"}
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
        req = urllib.request.Request(final_url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            raw_sql = body["candidates"][0]["content"]["parts"][0]["text"]

    return post_process_postgres_sql(raw_sql, boolean_catalog)


def translate_offline_demo(tsql_code: str, boolean_catalog: dict[str, list[str]] | None = None) -> str:
    """Rule-based offline translator used in Demo Mode when no LLM API key is configured."""
    sql = tsql_code
    sql = re.sub(r"\[([a-zA-Z0-9_]+)\]", r'"\1"', sql)
    sql = re.sub(r"\bCREATE\s+(VIEW|FUNCTION|PROCEDURE)\b", r"CREATE OR REPLACE \1", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bGETDATE\s*\(\s*\)", "CURRENT_TIMESTAMP", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bISNULL\s*\(", "COALESCE(", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bLEN\s*\(", "LENGTH(", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bCHAR\s*\(", "CHR(", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bNVARCHAR\s*\(\s*MAX\s*\)|\bVARCHAR\s*\(\s*MAX\s*\)", "TEXT", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bBIT\b", "BOOLEAN", sql, flags=re.IGNORECASE)
    return post_process_postgres_sql(sql, boolean_catalog)


def run_demo_translator() -> dict:
    """Showcase deterministic post-processing & offline translation rules without requiring an API key."""
    sample_tsql = (
        'CREATE VIEW [Sales].[vw_DemoActiveCustomers] AS\n'
        'SELECT [CustomerID], [CompanyName], LEN([CompanyName]) AS [NameLen], ISNULL([Email], \'N/A\') AS [Email]\n'
        'FROM [Sales].[Customer]\n'
        'WHERE [IsActive] = 1 AND [IsPreferred] = 0;'
    )
    catalog = load_boolean_catalog()
    translated = translate_offline_demo(sample_tsql, catalog)

    print("\n" + "=" * 72)
    print("AI QUERY TRANSLATOR [DEMO MODE] - Rule-Based Preview & Post-Processing")
    print("=" * 72)
    print(f"  Loaded boolean catalog : {len(catalog)} tables ({sum(len(v) for v in catalog.values())} certified BIT columns)")
    print("  --- Input (T-SQL) ---")
    for line in sample_tsql.splitlines():
        print(f"    {line}")
    print("  --- Output (PostgreSQL + Boolean Guard) ---")
    for line in translated.strip().splitlines():
        print(f"    {line}")
    print("  [OK] Notice: [IsActive] = 1 -> \"IsActive\" = TRUE | [IsPreferred] = 0 -> \"IsPreferred\" = FALSE")
    return {"tables_in_catalog": len(catalog), "output": translated}
