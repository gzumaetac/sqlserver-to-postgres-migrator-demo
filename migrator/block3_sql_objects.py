"""Block 3: DAG-based topological deployment of Views, Functions, Reports, and Stored Procedures."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from migrator.config import MigrationConfig, configure_windows_utf8

OBJECT_CATEGORIES = [
    "SQL_SCALAR_FUNCTION",
    "SQL_INLINE_TABLE_VALUED_FUNCTION",
    "SQL_TABLE_VALUED_FUNCTION",
    "VIEW",
    "VISTA_ADMINISTRATIVA",
    "REPORTE",
    "SQL_STORED_PROCEDURE",
]

# Strict PostgreSQL double-quoted schema.object reference matcher: "Schema"."Object"
REFERENCE_REGEX = re.compile(r'"([a-zA-Z0-9_]+)"\."([a-zA-Z0-9_]+)"')


@dataclass(frozen=True)
class SqlObjectEntry:
    canonical_name: str
    file_path: Path
    category: str


def strip_sql_comments_and_literals(sql_text: str) -> str:
    """Remove line comments, block comments, and string literals to avoid false dependency matches."""
    cleaned = re.sub(r"--.*?$", "", sql_text, flags=re.MULTILINE)
    cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"'(?:''|[^'])*'", "", cleaned)
    return cleaned


def scan_sql_catalog(base_path: Path) -> dict[str, SqlObjectEntry]:
    """Scan all category subdirectories under base_path and index .sql files."""
    catalog: dict[str, SqlObjectEntry] = {}
    for category in OBJECT_CATEGORIES:
        cat_dir = base_path / category
        if not cat_dir.exists():
            continue
        for sql_file in sorted(cat_dir.glob("*.sql")):
            parts = sql_file.stem.split(".", 1)
            schema, obj = (parts[0], parts[1]) if len(parts) == 2 else ("dbo", parts[0])
            canonical = f"{schema.lower()}.{obj.lower()}"
            catalog[canonical] = SqlObjectEntry(canonical, sql_file, category)
    return catalog


def build_dependency_graph(catalog: dict[str, SqlObjectEntry]) -> dict[str, set[str]]:
    """Build an adjacency map {object: {dependencies}} from double-quoted references."""
    graph: dict[str, set[str]] = {}
    for canonical, entry in catalog.items():
        content = entry.file_path.read_text(encoding="utf-8", errors="ignore")
        cleaned = strip_sql_comments_and_literals(content)
        deps: set[str] = set()
        for schema, obj in REFERENCE_REGEX.findall(cleaned):
            ref = f"{schema.lower()}.{obj.lower()}"
            if ref in catalog and ref != canonical:
                deps.add(ref)
        graph[canonical] = deps
    return graph


def compute_topological_order(
    catalog: dict[str, SqlObjectEntry],
    graph: dict[str, set[str]],
) -> tuple[list[SqlObjectEntry], bool]:
    """Return deployment-ordered SQL objects and whether a cycle fallback was required."""
    had_cycle = False
    working_graph = {k: set(v) for k, v in graph.items()}

    try:
        ordered_names = tuple(TopologicalSorter(working_graph).static_order())
    except CycleError as exc:
        had_cycle = True
        cycle_nodes = set(exc.args[1]) if len(exc.args) > 1 else set()
        for node in cycle_nodes:
            if node in working_graph:
                working_graph[node] = set()
        ordered_names = tuple(TopologicalSorter(working_graph).static_order())

    ordered_entries = [catalog[name] for name in ordered_names if name in catalog]
    return ordered_entries, had_cycle


def export_graph_mermaid(graph: dict[str, set[str]]) -> str:
    """Render the detected dependency graph as a Mermaid flowchart."""
    lines = ["flowchart LR"]
    node_ids = {name: f"n{i}" for i, name in enumerate(sorted(graph.keys()))}
    for name, nid in node_ids.items():
        lines.append(f'    {nid}["{name}"]')
    for obj, deps in sorted(graph.items()):
        for dep in sorted(deps):
            lines.append(f"    {node_ids[dep]} --> {node_ids[obj]}")
    return "\n".join(lines)


def _execute_statement(cursor, conn, sql_content: str) -> tuple[bool, str | None]:
    try:
        cursor.execute(sql_content)
        conn.commit()
        return True, None
    except Exception as exc:
        conn.rollback()
        return False, str(exc)


def run_block3(config: MigrationConfig, export_dag_path: Path | None = None) -> bool:
    """Deploy all PostgreSQL views, functions, and procedures in topological order."""
    import psycopg2
    from tqdm import tqdm

    configure_windows_utf8()
    base_path = config.queries_dir
    if not base_path.exists():
        raise FileNotFoundError(f"Configured PGSQL_RUTA_CONSULTAS path does not exist: {base_path}")

    t0 = time.time()
    catalog = scan_sql_catalog(base_path)
    if not catalog:
        print(f"[Block 3] No .sql files found under {base_path}")
        return True

    graph = build_dependency_graph(catalog)
    ordered, had_cycle = compute_topological_order(catalog, graph)
    elapsed = time.time() - t0
    total_edges = sum(len(v) for v in graph.values())

    print(f"\n[Block 3] Catalog: {len(catalog)} objects | Dependencies: {total_edges} edges | DAG sort: {elapsed:.3f}s")
    if had_cycle:
        print("  [!] Circular dependency detected and safely broken for fallback ordering.")

    if export_dag_path is not None:
        export_dag_path.write_text(export_graph_mermaid(graph), encoding="utf-8")
        print(f"  [OK] Exported Mermaid DAG to {export_dag_path}")

    log_file = config.logs_dir / "migration_block3.log"
    logging.basicConfig(filename=log_file, level=logging.ERROR, format="%(asctime)s - %(levelname)s - %(message)s")

    conn = psycopg2.connect(
        host=config.pgsql_host,
        port=config.pgsql_port,
        dbname=config.pgsql_db,
        user=config.pgsql_user,
        password=config.pgsql_pass,
    )
    cur = conn.cursor()

    succeeded = 0
    failed_pass1: list[tuple[SqlObjectEntry, str]] = []

    for entry in tqdm(ordered, desc="Block 3 - DAG Deploy", unit="obj"):
        sql_text = entry.file_path.read_text(encoding="utf-8", errors="ignore")
        ok, err = _execute_statement(cur, conn, sql_text)
        if ok:
            succeeded += 1
        else:
            failed_pass1.append((entry, err or "Unknown error"))

    # Safety micro-retry pass for dynamic or cyclic references
    failed_final: list[tuple[SqlObjectEntry, str]] = []
    if failed_pass1:
        print(f"  [*] Running micro-retry pass for {len(failed_pass1)} deferred objects...")
        for entry, _ in failed_pass1:
            sql_text = entry.file_path.read_text(encoding="utf-8", errors="ignore")
            ok, err = _execute_statement(cur, conn, sql_text)
            if ok:
                succeeded += 1
            else:
                failed_final.append((entry, err or "Unknown error"))
                logging.error("%s (%s): %s", entry.file_path.name, entry.category, err)

    # Configure search_path for ERP compatibility
    try:
        cur.execute(f'ALTER ROLE "{config.pgsql_user}" IN DATABASE "{config.pgsql_db}" SET search_path TO dbo, public;')
        conn.commit()
        print(f"  [OK] Configured search_path TO dbo, public for role '{config.pgsql_user}'.")
    except Exception as exc:
        conn.rollback()
        print(f"  [!] Warning configuring search_path: {exc}")

    cur.close()
    conn.close()

    _print_category_report(ordered, failed_final, log_file)
    return len(failed_final) == 0


def _print_category_report(
    ordered: list[SqlObjectEntry],
    failed_final: list[tuple[SqlObjectEntry, str]],
    log_file: Path,
) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    total = len(ordered)
    passed = total - len(failed_final)
    print("\n" + "=" * 60)
    print(f"BLOCK 3 SUMMARY ({timestamp})")
    print(f"  Total: {total} | Passed: {passed} ({(passed / total * 100):.1f}%) | Failed: {len(failed_final)}")
    print("=" * 60)

    failed_by_cat: dict[str, list[str]] = {}
    for entry, _ in failed_final:
        failed_by_cat.setdefault(entry.category, []).append(entry.file_path.name)

    for category in OBJECT_CATEGORIES:
        cat_items = [e for e in ordered if e.category == category]
        if not cat_items:
            continue
        cat_errs = failed_by_cat.get(category, [])
        print(f"  - {category:<32}: {len(cat_items) - len(cat_errs)}/{len(cat_items)} passed")
        for fname in cat_errs:
            print(f"      x {fname}")

    if failed_final:
        print(f"\n  [!] Error details logged to: {log_file}")


def run_demo_block3(sample_pg_dir: Path) -> dict:
    """Run the REAL DAG analyzer & topological sorter on the bundled sample PostgreSQL scripts."""
    t0 = time.time()
    catalog = scan_sql_catalog(sample_pg_dir)
    graph = build_dependency_graph(catalog)
    ordered, had_cycle = compute_topological_order(catalog, graph)
    elapsed_ms = (time.time() - t0) * 1000
    total_edges = sum(len(v) for v in graph.values())

    print("\n" + "=" * 72)
    print("BLOCK 3 [DEMO MODE] - Real DAG Dependency Analysis & Topological Sort")
    print("=" * 72)
    print(f"  Source folder   : {sample_pg_dir}")
    print(f"  Objects indexed : {len(catalog)} | Dependency edges detected: {total_edges} ({elapsed_ms:.2f} ms)")
    print(f"  Cycle detected  : {'Yes (fallback applied)' if had_cycle else 'No (strict DAG)'}")
    print("  Calculated deployment order:")
    for idx, entry in enumerate(ordered, start=1):
        deps = sorted(graph.get(entry.canonical_name, set()))
        dep_note = f"  <- depends on: {', '.join(deps)}" if deps else "  (root object)"
        print(f"    {idx}. [{entry.category:<25}] {entry.file_path.name}{dep_note}")
    print("  [OK] Post-step: ALTER ROLE ... SET search_path TO dbo, public;")

    return {
        "objects": len(ordered),
        "edges": total_edges,
        "had_cycle": had_cycle,
        "order": [e.canonical_name for e in ordered],
        "mermaid": export_graph_mermaid(graph),
    }


if __name__ == "__main__":
    cfg = MigrationConfig.from_env()
    run_block3(cfg)
