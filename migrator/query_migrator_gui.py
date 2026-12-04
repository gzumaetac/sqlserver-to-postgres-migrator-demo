"""Tkinter desktop application for managing, extracting, and translating SQL queries to PostgreSQL."""

from __future__ import annotations

import csv
import os
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from migrator.config import MigrationConfig
from migrator.query_translator import (
    load_boolean_catalog,
    translate_offline_demo,
    translate_with_llm,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class QueryMigratorGUI:
    """Desktop workbench to track SQL Server extraction and AI-assisted PostgreSQL translation."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("SQL Server -> PostgreSQL Query Migrator (Demo v2.0)")
        self.root.minsize(960, 620)

        self.config = MigrationConfig.from_env(PROJECT_ROOT)
        self.boolean_catalog = load_boolean_catalog()
        self.rows: list[dict[str, str]] = []
        self.sql_root = PROJECT_ROOT / "sample_queries" / "sql"
        self.pg_root = PROJECT_ROOT / "sample_queries" / "postgres"

        self.demo_mode_var = tk.BooleanVar(value=True)
        self._build_ui()

        default_inventory = PROJECT_ROOT / "sample_queries" / "inventory.csv"
        if default_inventory.exists():
            self._load_inventory_file(default_inventory, silent=True)

    def _build_ui(self) -> None:
        top = ttk.Frame(self.root)
        top.pack(fill=tk.X, padx=8, pady=6)

        ttk.Button(top, text="Load Inventory (CSV/XLSX)", command=self.load_inventory_dialog).pack(side=tk.LEFT)
        ttk.Checkbutton(top, text="Offline Demo Mode", variable=self.demo_mode_var).pack(side=tk.LEFT, padx=(10, 4))

        ttk.Label(top, text="LLM API URL:").pack(side=tk.LEFT, padx=(8, 2))
        self.url_entry = ttk.Entry(top)
        self.url_entry.insert(0, self.config.llm_api_url)
        self.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)

        ttk.Label(top, text="API Key:").pack(side=tk.LEFT, padx=(6, 2))
        self.key_entry = ttk.Entry(top, width=28, show="*")
        self.key_entry.insert(0, self.config.llm_api_key)
        self.key_entry.pack(side=tk.LEFT, padx=4)

        ttk.Button(top, text="Run Batch Translation", command=self.start_batch).pack(side=tk.RIGHT, padx=(6, 0))

        # Filters
        filters = ttk.LabelFrame(self.root, text="Filters")
        filters.pack(fill=tk.X, padx=8, pady=4)

        ttk.Label(filters, text="Object Type:").pack(side=tk.LEFT, padx=6, pady=4)
        self.combo_type = ttk.Combobox(filters, state="readonly", width=30)
        self.combo_type.pack(side=tk.LEFT, padx=4, pady=4)
        self.combo_type.bind("<<ComboboxSelected>>", lambda _e: self.refresh_table())

        ttk.Label(filters, text="Search Name:").pack(side=tk.LEFT, padx=(12, 4))
        self.search_entry = ttk.Entry(filters)
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6, pady=4)
        self.search_entry.bind("<KeyRelease>", lambda _e: self.refresh_table())

        # Table
        table_frame = ttk.Frame(self.root)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        columns = ("TipoObjeto", "Seccion", "Objeto", "SQL", "Postgres")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        scrollbar = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        widths = {"TipoObjeto": 230, "Seccion": 110, "Objeto": 290, "SQL": 80, "Postgres": 80}
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=widths[col], anchor=tk.CENTER if col in ("SQL", "Postgres") else tk.W)

        self.status_bar = ttk.Label(
            self.root,
            text="Ready | Load sample_queries/inventory.csv or an Excel catalog (.xlsx)",
            relief=tk.SUNKEN,
            anchor=tk.W,
        )
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    def load_inventory_dialog(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select Query Inventory",
            filetypes=[("CSV or Excel", "*.csv *.xlsx"), ("CSV", "*.csv"), ("Excel", "*.xlsx")],
        )
        if selected:
            self._load_inventory_file(Path(selected), silent=False)

    def _load_inventory_file(self, path: Path, silent: bool = False) -> None:
        try:
            loaded: list[dict[str, str]] = []
            if path.suffix.lower() == ".csv":
                with path.open("r", encoding="utf-8-sig", newline="") as fh:
                    for row in csv.DictReader(fh):
                        if row.get("Estatus SQL", "").strip() == "OK" and row.get("Aprobado", "").strip() == "SI":
                            loaded.append(row)
            else:
                import pandas as pd

                df = pd.read_excel(path, sheet_name="Consultas", engine="openpyxl")
                df["Estatus SQL"] = df["Estatus SQL"].astype(str).str.strip()
                df["Aprobado"] = df["Aprobado"].astype(str).str.strip()
                df = df[(df["Estatus SQL"] == "OK") & (df["Aprobado"] == "SI")]
                loaded = df.to_dict(orient="records")

            self.rows = loaded
            types = ["All"] + sorted({r["TipoObjeto"] for r in self.rows})
            self.combo_type["values"] = types
            self.combo_type.current(0)
            self.refresh_table()
            if not silent:
                messagebox.showinfo("Loaded", f"Loaded {len(self.rows)} approved SQL objects from {path.name}.")
        except Exception as exc:
            messagebox.showerror("Load Error", str(exc))

    def _paths_for(self, obj_type: str, section: str, name: str) -> tuple[Path, Path]:
        safe_name = re.sub(r'[<>:"/\\|?*]', "_", name)
        fname = f"{section}.{safe_name}.sql"
        return self.sql_root / obj_type / fname, self.pg_root / obj_type / fname

    def refresh_table(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)

        sel_type = self.combo_type.get()
        needle = self.search_entry.get().strip().lower()

        sql_ok = 0
        pg_ok = 0
        shown = 0

        for row in self.rows:
            obj_type = str(row["TipoObjeto"])
            section = str(row["Seccion"])
            name = str(row["Objeto"])

            if sel_type and sel_type != "All" and obj_type != sel_type:
                continue
            if needle and needle not in name.lower():
                continue

            sql_path, pg_path = self._paths_for(obj_type, section, name)
            has_sql = sql_path.exists()
            has_pg = pg_path.exists()
            sql_ok += int(has_sql)
            pg_ok += int(has_pg)
            shown += 1

            self.tree.insert(
                "",
                "end",
                values=(obj_type, section, name, "OK" if has_sql else "--", "OK" if has_pg else "--"),
            )

        self.status_bar.config(
            text=f"Showing: {shown} objects | T-SQL Extracted: {sql_ok}/{shown} | PostgreSQL Translated: {pg_ok}/{shown}"
        )

    def start_batch(self) -> None:
        items = [self.tree.item(iid, "values") for iid in self.tree.get_children()]
        if not items:
            messagebox.showwarning("Empty", "No objects to process.")
            return
        threading.Thread(target=self._run_batch_worker, args=(items,), daemon=True).start()

    def _run_batch_worker(self, items: list[tuple[str, ...]]) -> None:
        demo_mode = self.demo_mode_var.get()
        api_url = self.url_entry.get().strip()
        api_key = self.key_entry.get().strip()
        translated_count = 0
        errors: list[str] = []

        for obj_type, section, name, _sql_flag, _pg_flag in items:
            sql_path, pg_path = self._paths_for(obj_type, section, name)
            if not sql_path.exists():
                errors.append(f"Missing T-SQL source: {sql_path.name}")
                continue
            if pg_path.exists():
                continue

            tsql_content = sql_path.read_text(encoding="utf-8", errors="ignore")
            try:
                if demo_mode or not api_url:
                    pg_sql = translate_offline_demo(tsql_content, self.boolean_catalog)
                else:
                    pg_sql = translate_with_llm(api_url, api_key, tsql_content, self.boolean_catalog)

                pg_path.parent.mkdir(parents=True, exist_ok=True)
                pg_path.write_text(pg_sql, encoding="utf-8")
                translated_count += 1
                self.root.after(0, self.refresh_table)
            except Exception as exc:
                errors.append(f"{section}.{name}: {exc}")

        summary = f"Batch finished. Newly translated: {translated_count}. Errors: {len(errors)}."
        if errors:
            summary += "\n\n" + "\n".join(errors[:5])
        self.root.after(0, lambda: messagebox.showinfo("Batch Complete", summary))


def main() -> None:
    root = tk.Tk()
    QueryMigratorGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
