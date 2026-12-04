# SQL Server → PostgreSQL Migration Toolkit (Demo)

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![SQL Server](https://img.shields.io/badge/SQL%20Server-2022-CC2927?logo=microsoftsqlserver&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose%20Ready-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green.svg)

An end-to-end **SQL Server (T-SQL) to PostgreSQL** database and SQL logic migration toolkit built for enterprise ERP migrations. It preserves original mixed-case identifiers (`"Schema"."Table"."Column"`), migrates schema/data/constraints in deterministic stages, resolves object dependencies via a **Directed Acyclic Graph (DAG)** topological sort, and includes an **AI-assisted T-SQL → PL/pgSQL query translator** (Gemini / Groq) with deterministic post-processing.

> **Sanitized Open-Source Demo**: All database schemas, seed records, and SQL scripts in this repository belong to a synthetic `DemoERP` database (`dbo`, `Sales`, `Inventory`) — zero proprietary code or credentials.

---

## Architecture Overview

```mermaid
flowchart LR
    MSSQL[(SQL Server Source)] --> B1["Block 1: Schema & Bulk Data\n(Type Mapping + NULL-safe RTRIM)"]
    B1 --> B2["Block 2: 7-Phase Integrity\n(NOT NULL, Identities, PK, UQ, Defaults, FK, setval)"]
    MSSQL --> QT["AI Query Translator\n(Gemini / Groq + Deterministic Guard)"]
    QT --> PGSQL_FILES["Translated PL/pgSQL Files\n(Functions, Views, Procedures)"]
    PGSQL_FILES --> B3["Block 3: DAG Topological Deploy\n(graphlib.TopologicalSorter + Micro-Retry)"]
    B2 --> PG[(PostgreSQL Target)]
    B3 --> PG
```

### Key Features

- **Block 1 — Schema Replication, Type Audit & Bulk Load** ([block1_schema_data.py](migrator/block1_schema_data.py))
  - Auto-provisions target database and business schemas while preserving mixed-case identifiers.
  - Maps SQL Server types to PostgreSQL equivalents and writes an audit log of non-trivial conversions.
  - Converts `BIT` to nullable `BOOLEAN` and applies `RTRIM` to fixed/variable character columns while **preserving SQL `NULL` values**.
- **Block 2 — 7-Phase Structural Integrity** ([block2_constraints.py](migrator/block2_constraints.py))
  - Executes constraints in strict dependency order: `NOT NULL` → `IDENTITY` sequences (`OWNED BY`) → `PRIMARY KEY` → `UNIQUE` → `DEFAULT` → `FOREIGN KEY (NOT VALID)` → `setval()` sequence synchronization.
  - Automatically truncates identifiers exceeding PostgreSQL's 63-byte limit using a deterministic 7-char MD5 suffix (`safe_identifier`).
  - Translates SQL Server defaults (`GETDATE()` → `CURRENT_TIMESTAMP`, `NEWID()` → `gen_random_uuid()`, `BIT` `0/1` → `false/true`).
- **Block 3 — DAG Topological Deployment** ([block3_sql_objects.py](migrator/block3_sql_objects.py))
  - Scans SQL object directories (`SQL_SCALAR_FUNCTION`, `SQL_INLINE_TABLE_VALUED_FUNCTION`, `SQL_TABLE_VALUED_FUNCTION`, `VIEW`, `VISTA_ADMINISTRATIVA`, `REPORTE`, `SQL_STORED_PROCEDURE`).
  - Strips SQL comments and string literals, parses `"Schema"."Object"` references, builds a dependency graph, and orders deployment with `graphlib.TopologicalSorter` (with automatic circular-dependency fallback and micro-retry).
  - Exports dependency graphs to Mermaid (`--export-dag`) and configures PostgreSQL `search_path`.
- **AI Query Translator & Desktop Workbench** ([query_translator.py](migrator/query_translator.py), [query_migrator_gui.py](migrator/query_migrator_gui.py))
  - Supports **Google Gemini** (`gemini-2.5-flash`) and **Groq** (`llama-3.3-70b-versatile`) with a 14-rule strict translation prompt (`REFCURSOR` procedures, `JSONB`, `CREATE TEMPORARY TABLE ... ON COMMIT DROP`, double-quoted identifiers).
  - Applies deterministic post-processing: removes invalid `DECLARE ... TABLE(...)` blocks and enforces `= TRUE` / `= FALSE` on certified boolean columns loaded from [config/boolean_columns.json](config/boolean_columns.json).
  - Includes a Tkinter desktop workbench with CSV/Excel inventory filtering and an **Offline Demo Mode**.

---

## Quickstart 1 — Instant Offline Demo (Zero Setup)

No SQL Server, PostgreSQL, Docker, or API key required. Runs using Python's standard library (Python 3.10+):

```bash
python -m migrator.run_pipeline --mode demo
```

What this demonstrates live in your terminal:
1. **Block 1**: Schema & SQL Server → PostgreSQL type mapping audit.
2. **Block 2**: 7-phase constraints, default translation, and 63-char MD5 identifier guard.
3. **Block 3**: **Real** static analysis and topological sort over the 7 SQL files in `sample_queries/postgres/`.
4. **AI Translator**: Offline rule-based preview + deterministic boolean column guard.

You can also export the detected Block 3 dependency graph as a Mermaid file:

```bash
python -m migrator.run_pipeline --mode demo --export-dag dag_output.mmd
```

### Sample DAG Resolved in Demo Mode

```mermaid
flowchart LR
    fn_clean["dbo.fn_cleantext"] --> vw_cust["sales.vw_activecustomers"]
    fn_clean --> fn_low["inventory.fn_lowstockproducts"]
    fn_line["sales.fn_calculatelinetotal"] --> vw_ord["sales.vw_ordersummary"]
    vw_cust --> vw_ord
    vw_ord --> sp_ord["sales.sp_getcustomerorders"]
    fn_low --> sp_restock["inventory.sp_restockalert"]
```

---

## Quickstart 2 — Full Live Migration with Docker (SQL Server 2022 + PostgreSQL 16)

1. **Copy the environment template** (defaults already match `docker-compose.yml`):

   ```bash
   cp .env.example .env
   ```

2. **Start SQL Server 2022, auto-seed `DemoERP`, and start PostgreSQL 16**:

   ```bash
   docker compose up -d
   ```

   Wait ~25 seconds for `migrator-demo-mssql-init` to finish seeding `DemoERP` (check with `docker logs migrator-demo-mssql-init`).

3. **Install Python dependencies and run the live 3-block migration**:

   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt

   python -m migrator.run_pipeline --mode live
   ```

   Or run specific blocks only:

   ```bash
   python -m migrator.run_pipeline --mode live --blocks 3
   ```

4. **Launch the Desktop Query Translator Workbench (Tkinter)**:

   ```bash
   python -m migrator.query_migrator_gui
   ```

---

## SQL Server → PostgreSQL Type Mapping

| SQL Server Type | PostgreSQL Target | Audited as Special Conversion |
|---|---|---|
| `varchar(max)`, `nvarchar(max)` | `TEXT` | Yes |
| `char(n)`, `nchar(n)` | `VARCHAR(n)` (+ NULL-safe `RTRIM`) | Yes |
| `varchar(n)`, `nvarchar(n)` | `VARCHAR(n)` | No |
| `decimal(p,s)`, `numeric(p,s)` | `NUMERIC(p,s)` | No |
| `money`, `smallmoney` | `NUMERIC(19,4)` | Yes |
| `bit` | `BOOLEAN` | Yes |
| `tinyint`, `smallint` / `int` / `bigint` | `SMALLINT` / `INTEGER` / `BIGINT` | No |
| `datetime`, `datetime2`, `smalldatetime` | `TIMESTAMP` | No |
| `datetimeoffset` | `TIMESTAMPTZ` | No |
| `uniqueidentifier` | `UUID` | Yes |
| `binary`, `varbinary`, `image` | `BYTEA` | Yes |
| `xml`, `hierarchyid`, `sql_variant`, `text`, `ntext` | `TEXT` | Yes |
| `sysname` | `VARCHAR(128)` | Yes |

---

## Project Structure

```text
sqlserver-to-postgres-migrator-demo/
├── config/
│   └── boolean_columns.json        # Externalized boolean column catalog for deterministic post-processing
├── docker/
│   └── mssql-init/
│       └── 01_seed_demo_erp.sql    # Synthetic DemoERP seed (3 schemas, 6 tables, FKs, Identities, Defaults)
├── migrator/
│   ├── config.py                   # .env loader + cross-platform ODBC/FreeTDS driver selection
│   ├── type_mapper.py              # Data type mapping + NULL-safe RTRIM sanitizer
│   ├── block1_schema_data.py       # Block 1: DB/Schema creation & chunked data migration
│   ├── block2_constraints.py       # Block 2: 7-phase constraints + MD5 identifier truncation
│   ├── block3_sql_objects.py       # Block 3: DAG dependency graph & topological deployment
│   ├── query_translator.py         # Gemini / Groq / Offline SQL translator + post-processor
│   ├── query_migrator_gui.py       # Tkinter desktop workbench (CSV/XLSX + Demo Mode)
│   └── run_pipeline.py             # Unified CLI orchestrator (--mode demo|live)
├── sample_queries/
│   ├── inventory.csv               # Sample query inventory
│   ├── sql/                        # T-SQL source objects
│   └── postgres/                   # Translated PL/pgSQL objects with multi-level dependencies
├── scripts/
│   ├── run_migration.bat           # Windows launcher with auto-venv
│   ├── run_migration.sh            # Linux/macOS launcher with auto-venv
│   └── post_migration_filters.sql  # Post-migration dynamic filter update example
├── tests/
│   └── test_migrator.py            # Automated unit test suite
├── docker-compose.yml              # SQL Server 2022 + PostgreSQL 16 local sandbox
├── .env.example
├── requirements.txt
└── LICENSE
```

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

The test suite verifies:
- Type mappings (including `nvarchar(max)`, `nchar`, `money`, `uniqueidentifier`, `varbinary`, `bit`)
- `NULL`-safe `RTRIM` sanitization
- 63-character MD5 identifier truncation determinism
- SQL Server `DEFAULT` expression translation
- DAG topological sort order and circular-dependency fallback handling
- Post-LLM deterministic cleanup (`DECLARE ... TABLE(...)` removal & boolean `= 0/1` → `FALSE/TRUE`)
- End-to-end CLI `--mode demo` execution

---

## License

MIT — see [LICENSE](LICENSE).
