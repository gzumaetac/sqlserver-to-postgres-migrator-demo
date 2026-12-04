"""Environment loading and database connection configuration."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus


def configure_windows_utf8() -> None:
    """Ensure UTF-8 console output on Windows terminals."""
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def load_env_file(env_path: Path | None = None) -> Path | None:
    """Load environment variables from .env with a native UTF-8-BOM fallback."""
    if env_path is None:
        env_path = Path.cwd() / ".env"

    if not env_path.exists():
        return None

    try:
        from dotenv import load_dotenv

        load_dotenv(dotenv_path=env_path)
    except ImportError:
        pass

    # Fallback parser in case python-dotenv isn't installed or struggled with BOM
    if os.getenv("PGSQL_DB") is None:
        with env_path.open("r", encoding="utf-8-sig") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

    return env_path


def detect_mssql_driver() -> str:
    """Return the appropriate SQL Server ODBC driver string for the current OS."""
    if sys.platform.startswith("win"):
        return "ODBC+Driver+17+for+SQL+Server"
    return "FreeTDS&tds_version=7.4"


@dataclass(frozen=True)
class MigrationConfig:
    mssql_host: str
    mssql_port: str
    mssql_db: str
    mssql_user: str
    mssql_pass: str
    pgsql_host: str
    pgsql_port: str
    pgsql_db: str
    pgsql_user: str
    pgsql_pass: str
    queries_dir: Path
    logs_dir: Path
    llm_api_url: str = ""
    llm_api_key: str = ""

    @classmethod
    def from_env(cls, project_root: Path | None = None) -> "MigrationConfig":
        root = (project_root or Path(__file__).resolve().parent.parent).resolve()
        load_env_file(root / ".env")

        raw_queries = os.getenv("PGSQL_RUTA_CONSULTAS", "./sample_queries/postgres").strip().strip('"').strip("'")
        queries_path = Path(raw_queries)
        if not queries_path.is_absolute():
            queries_path = (root / queries_path).resolve()

        logs_dir = root / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)

        return cls(
            mssql_host=os.getenv("MSSQL_HOST", "localhost"),
            mssql_port=os.getenv("MSSQL_PORT", "1433"),
            mssql_db=os.getenv("MSSQL_DB", "DemoERP"),
            mssql_user=os.getenv("MSSQL_USER", "sa"),
            mssql_pass=os.getenv("MSSQL_PASS", ""),
            pgsql_host=os.getenv("PGSQL_HOST", "localhost"),
            pgsql_port=os.getenv("PGSQL_PORT", "5432"),
            pgsql_db=os.getenv("PGSQL_DB", "demo_erp_pg"),
            pgsql_user=os.getenv("PGSQL_USER", "postgres"),
            pgsql_pass=os.getenv("PGSQL_PASS", ""),
            queries_dir=queries_path,
            logs_dir=logs_dir,
            llm_api_url=os.getenv("LLM_API_URL", "").strip(),
            llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        )

    def validate_db_credentials(self) -> list[str]:
        missing = []
        for field_name, env_key in (
            ("mssql_host", "MSSQL_HOST"),
            ("mssql_db", "MSSQL_DB"),
            ("mssql_user", "MSSQL_USER"),
            ("mssql_pass", "MSSQL_PASS"),
            ("pgsql_host", "PGSQL_HOST"),
            ("pgsql_db", "PGSQL_DB"),
            ("pgsql_user", "PGSQL_USER"),
            ("pgsql_pass", "PGSQL_PASS"),
        ):
            if not getattr(self, field_name):
                missing.append(env_key)
        return missing

    @property
    def mssql_url(self) -> str:
        driver = detect_mssql_driver()
        user = quote_plus(self.mssql_user)
        pwd = quote_plus(self.mssql_pass)
        return f"mssql+pyodbc://{user}:{pwd}@{self.mssql_host}:{self.mssql_port}/{self.mssql_db}?driver={driver}"

    @property
    def pgsql_maintenance_url(self) -> str:
        user = quote_plus(self.pgsql_user)
        pwd = quote_plus(self.pgsql_pass)
        return f"postgresql://{user}:{pwd}@{self.pgsql_host}:{self.pgsql_port}/postgres"

    @property
    def pgsql_url(self) -> str:
        user = quote_plus(self.pgsql_user)
        pwd = quote_plus(self.pgsql_pass)
        return f"postgresql://{user}:{pwd}@{self.pgsql_host}:{self.pgsql_port}/{self.pgsql_db}"
