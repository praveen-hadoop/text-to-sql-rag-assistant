"""Runtime settings, read from environment variables (or a .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional: load .env when python-dotenv is installed
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "demo.db"


@dataclass
class Settings:
    # SQLAlchemy URL. Default: the bundled SQLite sample.
    # SQL Server example:
    #   mssql+pyodbc://user:pass@host/AdventureWorksLT?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes
    # The bundled sample opens read-only (mode=ro), so even a bug cannot change it.
    database_url: str = field(default_factory=lambda: os.getenv(
        "DATABASE_URL", f"sqlite:///file:{DEFAULT_DB}?mode=ro&immutable=1&uri=true"))
    # Schema to introspect (e.g. "SalesLT" for AdventureWorksLT on SQL Server). None = default schema.
    db_schema: str | None = field(default_factory=lambda: os.getenv("DB_SCHEMA") or None)
    # LLM provider: "openai" or "gemini"
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "openai"))
    llm_model: str | None = field(default_factory=lambda: os.getenv("LLM_MODEL") or None)
    # Retrieval
    top_k: int = field(default_factory=lambda: int(os.getenv("TOP_K", "4")))
    docs_dir: Path = field(default_factory=lambda: Path(os.getenv("DOCS_DIR", str(ROOT / "docs"))))
    # Safety
    max_rows: int = field(default_factory=lambda: int(os.getenv("MAX_ROWS", "200")))
    max_attempts: int = field(default_factory=lambda: int(os.getenv("MAX_ATTEMPTS", "2")))


def get_settings() -> Settings:
    return Settings()
