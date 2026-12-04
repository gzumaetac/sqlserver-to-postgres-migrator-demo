"""Unit tests for the SQL Server -> PostgreSQL Migration Toolkit."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from migrator.block2_constraints import PG_MAX_IDENTIFIER_LEN, safe_identifier, translate_default_expression
from migrator.block3_sql_objects import (
    SqlObjectEntry,
    build_dependency_graph,
    compute_topological_order,
    scan_sql_catalog,
    strip_sql_comments_and_literals,
)
from migrator.query_translator import (
    enforce_boolean_comparisons,
    load_boolean_catalog,
    post_process_postgres_sql,
    remove_declare_table_blocks,
    translate_offline_demo,
)
from migrator.run_pipeline import main as pipeline_main
from migrator.type_mapper import map_sqlserver_type, rtrim_preserving_null

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestTypeMapper(unittest.TestCase):
    def test_special_type_mappings(self) -> None:
        self.assertEqual(map_sqlserver_type("nvarchar", max_length=-1, with_sqlalchemy=False).pg_ddl_type, "TEXT")
        self.assertEqual(map_sqlserver_type("nchar", max_length=20, with_sqlalchemy=False).pg_ddl_type, "VARCHAR(10)")
        self.assertEqual(map_sqlserver_type("char", max_length=12, with_sqlalchemy=False).pg_ddl_type, "VARCHAR(12)")
        self.assertEqual(map_sqlserver_type("money", with_sqlalchemy=False).pg_ddl_type, "NUMERIC(19,4)")
        self.assertEqual(map_sqlserver_type("uniqueidentifier", with_sqlalchemy=False).pg_ddl_type, "UUID")
        self.assertEqual(map_sqlserver_type("varbinary", with_sqlalchemy=False).pg_ddl_type, "BYTEA")
        self.assertEqual(map_sqlserver_type("bit", with_sqlalchemy=False).pg_ddl_type, "BOOLEAN")

    def test_rtrim_preserves_null_and_trims_strings(self) -> None:
        self.assertIsNone(rtrim_preserving_null(None))
        self.assertIsNone(rtrim_preserving_null(float("nan")))
        self.assertEqual(rtrim_preserving_null("SKU-1001    "), "SKU-1001")
        self.assertEqual(rtrim_preserving_null("  keep-left  "), "  keep-left")


class TestBlock2Constraints(unittest.TestCase):
    def test_safe_identifier_within_limit(self) -> None:
        short = "PK_Sales_OrderHeader"
        self.assertEqual(safe_identifier(short), short)

    def test_safe_identifier_truncates_with_deterministic_hash(self) -> None:
        long_name = "FK_Inventory_Product_Category_With_Very_Long_Identifier_Name_Exceeding_63_Chars"
        result1 = safe_identifier(long_name)
        result2 = safe_identifier(long_name)
        self.assertEqual(result1, result2)
        self.assertLessEqual(len(result1), PG_MAX_IDENTIFIER_LEN)
        self.assertEqual(len(result1), 63)

    def test_translate_default_expressions(self) -> None:
        self.assertEqual(translate_default_expression("(getdate())", "datetime"), "CURRENT_TIMESTAMP")
        self.assertEqual(translate_default_expression("(newid())", "uniqueidentifier"), "gen_random_uuid()")
        self.assertEqual(translate_default_expression("((1))", "bit"), "true")
        self.assertEqual(translate_default_expression("((0))", "bit"), "false")
        self.assertEqual(translate_default_expression("(N'PENDING')", "varchar"), "'PENDING'")
        self.assertEqual(translate_default_expression("('')", "int"), "0")


class TestBlock3DagSorting(unittest.TestCase):
    def test_strip_comments_and_literals_avoids_false_refs(self) -> None:
        sql = """
        -- Reference in comment: "dbo"."FakeCommentObj"
        /* Block comment: "Sales"."FakeBlockObj" */
        SELECT 'Literal "Inventory"."FakeLiteralObj"' FROM "Sales"."RealTable";
        """
        cleaned = strip_sql_comments_and_literals(sql)
        self.assertNotIn("FakeCommentObj", cleaned)
        self.assertNotIn("FakeBlockObj", cleaned)
        self.assertNotIn("FakeLiteralObj", cleaned)
        self.assertIn('"Sales"."RealTable"', cleaned)

    def test_sample_queries_topological_order(self) -> None:
        pg_dir = PROJECT_ROOT / "sample_queries" / "postgres"
        catalog = scan_sql_catalog(pg_dir)
        self.assertEqual(len(catalog), 7)

        graph = build_dependency_graph(catalog)
        ordered, had_cycle = compute_topological_order(catalog, graph)
        self.assertFalse(had_cycle)

        positions = {entry.canonical_name: idx for idx, entry in enumerate(ordered)}
        self.assertLess(positions["dbo.fn_cleantext"], positions["sales.vw_activecustomers"])
        self.assertLess(positions["dbo.fn_cleantext"], positions["inventory.fn_lowstockproducts"])
        self.assertLess(positions["sales.vw_activecustomers"], positions["sales.vw_ordersummary"])
        self.assertLess(positions["sales.fn_calculatelinetotal"], positions["sales.vw_ordersummary"])
        self.assertLess(positions["sales.vw_ordersummary"], positions["sales.sp_getcustomerorders"])
        self.assertLess(positions["inventory.fn_lowstockproducts"], positions["inventory.sp_restockalert"])

    def test_cycle_fallback_does_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            f1 = p / "dbo.a.sql"
            f2 = p / "dbo.b.sql"
            f1.write_text('SELECT * FROM "dbo"."b";', encoding="utf-8")
            f2.write_text('SELECT * FROM "dbo"."a";', encoding="utf-8")
            catalog = {
                "dbo.a": SqlObjectEntry("dbo.a", f1, "VIEW"),
                "dbo.b": SqlObjectEntry("dbo.b", f2, "VIEW"),
            }
            graph = build_dependency_graph(catalog)
            ordered, had_cycle = compute_topological_order(catalog, graph)
            self.assertTrue(had_cycle)
            self.assertEqual(len(ordered), 2)


class TestQueryTranslator(unittest.TestCase):
    def test_remove_declare_table_and_enforce_booleans(self) -> None:
        raw = (
            '```sql\n'
            'DECLARE\n'
            '    "TempRows" TABLE (\n'
            '        "ID" INT\n'
            '    );\n'
            'BEGIN\n'
            '    SELECT * FROM "Sales"."Customer" WHERE "IsActive" = 1 AND "IsPreferred" = 0;\n'
            'END;\n'
            '```'
        )
        catalog = load_boolean_catalog()
        cleaned = post_process_postgres_sql(raw, catalog)
        self.assertNotIn("TABLE (", cleaned)
        self.assertIn('"IsActive" = TRUE', cleaned)
        self.assertIn('"IsPreferred" = FALSE', cleaned)

    def test_offline_demo_translation(self) -> None:
        tsql = "CREATE VIEW [Sales].[vw_X] AS SELECT LEN([Name]), ISNULL([Email], '') FROM [Sales].[Customer] WHERE [IsActive] = 1;"
        pg = translate_offline_demo(tsql, {"Customer": ["IsActive"]})
        self.assertIn('CREATE OR REPLACE VIEW "Sales"."vw_X"', pg)
        self.assertIn('LENGTH("Name")', pg)
        self.assertIn('COALESCE("Email", \'\')', pg)
        self.assertIn('"IsActive" = TRUE', pg)

    def test_enforce_boolean_not_equal(self) -> None:
        sql = 'SELECT * FROM "Sales"."OrderHeader" WHERE "IsCancelled" <> 1;'
        res = enforce_boolean_comparisons(sql, {"OrderHeader": ["IsCancelled"]})
        self.assertIn('"IsCancelled" = FALSE', res)

    def test_remove_declare_table_alias_fix(self) -> None:
        sql = 'SELECT "a"."ID" FROM "Sales"."Customer" AS "a";'
        self.assertIn('AS "A"', remove_declare_table_blocks(sql))


class TestCliDemoMode(unittest.TestCase):
    def test_cli_demo_mode_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dag_file = Path(tmp) / "dag.mmd"
            exit_code = pipeline_main(["--mode", "demo", "--export-dag", str(dag_file)])
            self.assertEqual(exit_code, 0)
            self.assertTrue(dag_file.exists())
            dag_text = dag_file.read_text(encoding="utf-8")
            self.assertIn("flowchart LR", dag_text)
            self.assertIn("sales.sp_getcustomerorders", dag_text)


if __name__ == "__main__":
    unittest.main()
