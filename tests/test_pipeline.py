"""End-to-end pipeline tests against the bundled SQLite sample, with a scripted
model in place of a real LLM (no API key needed)."""
import json
from pathlib import Path

import pytest

from evals.run_evals import results_match
from scripts.make_demo_db import build
from t2sql.db import make_engine, run_query
from t2sql.llm import ScriptedModel
from t2sql.pipeline import TextToSQL, extract_sql
from t2sql.retriever import Retriever, load_glossary, tokenize
from t2sql.schema import build_schema_cards

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    db = build(tmp_path_factory.mktemp("db") / "demo.db")
    return make_engine(f"sqlite:///{db}")


@pytest.fixture(scope="module")
def retriever(engine):
    docs = build_schema_cards(engine) + load_glossary(ROOT / "docs")
    return Retriever(docs)


def test_tokenize_splits_camel_case():
    toks = tokenize("SalesOrderHeader.ListPrice")
    assert {"sales", "order", "header", "list", "price"} <= set(toks)


def test_schema_cards_cover_all_tables(engine):
    titles = {d.title for d in build_schema_cards(engine)}
    assert titles == {"Customer", "Product", "ProductCategory", "SalesOrderDetail", "SalesOrderHeader"}


def test_retrieval_finds_revenue_definition(retriever):
    hits = retriever.search("total revenue in 2025", k=4)
    ids = [d.id for d in hits]
    assert "glossary:Revenue" in ids
    assert any(d.kind == "table" for d in hits)


def test_retrieval_adds_fk_neighbours(retriever):
    hits = retriever.search("order detail line total", k=1)
    titles = {d.title for d in hits}
    assert "SalesOrderDetail" in titles
    assert "SalesOrderHeader" in titles  # pulled in via foreign key


def test_extract_sql_from_fence():
    assert extract_sql("```sql\nSELECT 1\n```") == "SELECT 1"


def test_happy_path(engine, retriever):
    model = ScriptedModel(["```sql\nSELECT COUNT(*) AS n FROM Customer\n```", "We have 30 customers."])
    ans = TextToSQL(engine, retriever, model).ask("How many customers do we have?")
    assert ans.ok and int(ans.data.iloc[0, 0]) == 30
    assert ans.explanation == "We have 30 customers."
    assert ans.attempts == 1


def test_self_corrects_after_db_error(engine, retriever):
    model = ScriptedModel([
        "```sql\nSELECT COUNT(*) FROM Customers\n```",      # wrong table name
        "```sql\nSELECT COUNT(*) FROM Customer\n```",
        "30 customers.",
    ])
    ans = TextToSQL(engine, retriever, model).ask("How many customers?")
    assert ans.ok and ans.attempts == 2
    assert "Database error" in model.calls[1][-1][1]   # error was fed back


def test_blocks_destructive_sql(engine, retriever):
    model = ScriptedModel(["```sql\nDELETE FROM Customer\n```", "```sql\nDROP TABLE Customer\n```"])
    ans = TextToSQL(engine, retriever, model, explain=False).ask("delete everyone")
    assert not ans.ok and "safety guard" in ans.error
    assert int(run_query(engine, "SELECT COUNT(*) FROM Customer").iloc[0, 0]) == 30


def test_cannot_answer_passthrough(engine, retriever):
    model = ScriptedModel(["CANNOT_ANSWER: no employee data"])
    ans = TextToSQL(engine, retriever, model).ask("Who is the best employee?")
    assert not ans.ok and ans.error.startswith("CANNOT_ANSWER")


def test_gold_queries_run_and_self_match(engine):
    for line in (ROOT / "evals" / "questions.jsonl").read_text().splitlines():
        q = json.loads(line)
        df = run_query(engine, q["gold_sql"])
        assert len(df) > 0, q["id"]
        assert results_match(df, df)
