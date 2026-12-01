"""SQL safety guard.

Model-generated SQL is never trusted. Before anything runs:
  1. it must parse as exactly ONE statement in the target dialect,
  2. that statement must be a read-only query (SELECT / WITH ... SELECT / UNION),
  3. no write, DDL, EXEC or other side-effecting node may appear anywhere in the tree,
  4. a row limit is enforced (TOP for SQL Server, LIMIT elsewhere).

Run the app with a read-only database login as well; the guard is a second
line of defence, not the only one.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError


class UnsafeSQLError(ValueError):
    """Raised when generated SQL is not a single read-only query."""


# Expression types that change data, schema or session state.
_FORBIDDEN = tuple(
    t for t in (
        getattr(exp, name, None)
        for name in (
            "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "AlterTable",
            "TruncateTable", "Command", "Grant", "Revoke", "Use", "Set", "Transaction",
            "Commit", "Rollback", "Copy", "LoadData", "Into",
        )
    )
    if t is not None
)

_READ_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)


def validate_sql(sql: str, dialect: str, max_rows: int = 200) -> str:
    """Return a safe, row-limited version of `sql` or raise UnsafeSQLError."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise UnsafeSQLError("Empty SQL.")

    try:
        statements = [s for s in sqlglot.parse(cleaned, read=dialect) if s is not None]
    except ParseError as e:
        raise UnsafeSQLError(f"SQL did not parse: {e}") from e

    if len(statements) != 1:
        raise UnsafeSQLError(f"Expected exactly one statement, got {len(statements)}.")
    tree = statements[0]

    root = tree.this if isinstance(tree, exp.With) else tree
    if not isinstance(root, _READ_ROOTS):
        raise UnsafeSQLError(f"Only SELECT queries are allowed (got {type(root).__name__}).")

    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            raise UnsafeSQLError(f"Statement contains a forbidden operation: {type(node).__name__}.")

    limited = _enforce_limit(tree, max_rows)
    return limited.sql(dialect=dialect)


def _enforce_limit(tree: exp.Expression, max_rows: int) -> exp.Expression:
    """Add a row limit if none exists, or lower an existing one above max_rows."""
    target = tree
    if isinstance(target, exp.Select):
        existing = target.args.get("limit")
        if existing is not None:
            try:
                n = int(existing.expression.this)
                if n <= max_rows:
                    return tree
            except (AttributeError, ValueError, TypeError):
                pass
        return target.limit(max_rows)
    # UNION / INTERSECT / EXCEPT: wrap so the limit applies to the combined result
    return exp.select("*").from_(tree.subquery("q")).limit(max_rows)
