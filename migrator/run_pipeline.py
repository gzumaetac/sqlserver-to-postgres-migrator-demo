"""Unified CLI orchestrator for the SQL Server -> PostgreSQL Migration Toolkit."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from migrator.block1_schema_data import run_block1, run_demo_block1
from migrator.block2_constraints import run_block2, run_demo_block2
from migrator.block3_sql_objects import run_block3, run_demo_block3
from migrator.config import MigrationConfig, configure_windows_utf8
from migrator.query_translator import run_demo_translator


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m migrator.run_pipeline",
        description="SQL Server -> PostgreSQL Migration Toolkit (3-Block Pipeline + DAG + AI Query Translator)",
    )
    parser.add_argument(
        "--mode",
        choices=("demo", "live"),
        default="demo",
        help="'demo' runs an offline showcase with real DAG analysis (no DB needed); 'live' migrates real databases.",
    )
    parser.add_argument(
        "--blocks",
        default="1,2,3",
        help="Comma-separated blocks to run (e.g., '1,2,3' or '3'). Default: '1,2,3'.",
    )
    parser.add_argument(
        "--export-dag",
        type=Path,
        default=None,
        help="Optional output path to export the Block 3 dependency graph as a Mermaid diagram (.mmd).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_windows_utf8()
    args = parse_args(argv)
    selected_blocks = {b.strip() for b in args.blocks.split(",") if b.strip()}
    project_root = Path(__file__).resolve().parent.parent

    if args.mode == "demo":
        print("=" * 72)
        print("SQL SERVER -> POSTGRESQL MIGRATION TOOLKIT (OFFLINE DEMO MODE)")
        print("=" * 72)
        if "1" in selected_blocks:
            run_demo_block1()
        if "2" in selected_blocks:
            run_demo_block2()
        if "3" in selected_blocks:
            res = run_demo_block3(project_root / "sample_queries" / "postgres")
            if args.export_dag:
                args.export_dag.write_text(res["mermaid"], encoding="utf-8")
                print(f"\n  [OK] Exported Mermaid DAG to {args.export_dag}")
        run_demo_translator()
        print("\n" + "=" * 72)
        print("[SUCCESS] Demo completed. Ready for live Docker run: `docker compose up -d`")
        print("=" * 72)
        return 0

    # Live migration mode
    config = MigrationConfig.from_env(project_root)
    missing = config.validate_db_credentials()
    if missing:
        print(f"[ERROR] Missing required environment variables in .env: {', '.join(missing)}")
        print("        Copy .env.example to .env and configure your SQL Server & PostgreSQL credentials.")
        return 1

    print("=" * 72)
    print(f"SQL SERVER -> POSTGRESQL LIVE MIGRATION ({config.mssql_db} -> {config.pgsql_db})")
    print("=" * 72)

    all_ok = True
    if "1" in selected_blocks:
        if not run_block1(config):
            all_ok = False
            print("[WARN] Block 1 finished with errors. Check logs/migration_block1_2.log")

    if "2" in selected_blocks:
        if not run_block2(config):
            all_ok = False
            print("[WARN] Block 2 finished with errors. Check logs/migration_block1_2.log")

    if "3" in selected_blocks:
        if not run_block3(config, export_dag_path=args.export_dag):
            all_ok = False
            print("[WARN] Block 3 finished with errors. Check logs/migration_block3.log")

    print("\n" + "=" * 72)
    print("[SUCCESS] Live migration pipeline finished." if all_ok else "[DONE WITH WARNINGS] Review logs/ for details.")
    print("=" * 72)
    return 0 if all_ok else 2


if __name__ == "__main__":
    sys.exit(main())
