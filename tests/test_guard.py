import pytest

from t2sql.guard import UnsafeSQLError, validate_sql


@pytest.mark.parametrize("sql", [
    "DELETE FROM Customer",
    "UPDATE Product SET ListPrice = 0",
    "INSERT INTO Customer (CustomerID) VALUES (1)",
    "DROP TABLE Customer",
    "SELECT * FROM Customer; DROP TABLE Customer",
    "TRUNCATE TABLE Customer",
])
def test_rejects_writes_and_multiple_statements(sql):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql, "sqlite")


@pytest.mark.parametrize("sql", [
    "EXEC xp_cmdshell 'dir'",
    "SELECT * INTO #copy FROM Customer",
    "DELETE FROM SalesLT.Customer",
])
def test_rejects_tsql_side_effects(sql):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql, "tsql")


def test_adds_limit_sqlite():
    out = validate_sql("SELECT Name FROM Product", "sqlite", max_rows=50)
    assert "LIMIT 50" in out


def test_adds_top_tsql():
    out = validate_sql("SELECT Name FROM SalesLT.Product", "tsql", max_rows=50)
    assert "TOP 50" in out


def test_keeps_smaller_limit():
    out = validate_sql("SELECT Name FROM Product LIMIT 5", "sqlite", max_rows=50)
    assert "LIMIT 5" in out and "LIMIT 50" not in out


def test_lowers_larger_limit():
    out = validate_sql("SELECT Name FROM Product LIMIT 100000", "sqlite", max_rows=50)
    assert "LIMIT 50" in out


def test_allows_cte_and_union():
    validate_sql("WITH x AS (SELECT 1 AS a) SELECT a FROM x", "sqlite")
    out = validate_sql("SELECT 1 AS a UNION SELECT 2", "sqlite", max_rows=10)
    assert "LIMIT 10" in out


def test_strips_trailing_semicolon():
    validate_sql("SELECT 1;", "sqlite")
