"""Database access: engine creation, dialect detection and read-only execution."""
from __future__ import annotations

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def make_engine(database_url: str) -> Engine:
    return create_engine(database_url, pool_pre_ping=True)


def sqlglot_dialect(engine: Engine) -> str:
    """Map a SQLAlchemy dialect name to the sqlglot dialect used by the SQL guard."""
    name = engine.dialect.name
    return {
        "mssql": "tsql",
        "sqlite": "sqlite",
        "postgresql": "postgres",
        "mysql": "mysql",
    }.get(name, name)


def friendly_dialect(engine: Engine) -> str:
    """Human-readable dialect for the prompt."""
    return {
        "mssql": "Microsoft SQL Server (T-SQL)",
        "sqlite": "SQLite",
        "postgresql": "PostgreSQL",
        "mysql": "MySQL",
    }.get(engine.dialect.name, engine.dialect.name)


def run_query(engine: Engine, sql: str) -> pd.DataFrame:
    """Execute a (already validated) SELECT and return a DataFrame."""
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn)
