"""Execution-accuracy eval for the text-to-SQL pipeline.

For each question, the generated SQL and the gold SQL are both executed and
their result sets compared (order-insensitive, numbers rounded to 2 dp,
column names ignored). This measures whether the *answer* is right, not
whether the SQL text matches.

    python -m evals.run_evals                 # uses LLM_PROVIDER from .env
    python -m evals.run_evals --check-gold    # only verifies gold SQL runs (no LLM)
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from t2sql.config import get_settings
from t2sql.db import make_engine, run_query
from t2sql.retriever import Retriever, load_glossary
from t2sql.schema import build_schema_cards

HERE = Path(__file__).resolve().parent


def normalise(df: pd.DataFrame) -> list[tuple]:
    rows = []
    for row in df.itertuples(index=False, name=None):
        norm = []
        for v in row:
            if isinstance(v, float):
                v = round(v, 2)
            norm.append(str(v))
        rows.append(tuple(norm))
    return sorted(rows)


def results_match(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    """Equal row sets. If gold has fewer columns, accept extra columns in the prediction
    as long as the gold columns appear (in order) among them."""
    if len(a) != len(b):
        return False
    if a.shape[1] == b.shape[1]:
        return normalise(a) == normalise(b)
    remaining = [set(p) for p in normalise(a)]
    for g in normalise(b):
        hit = next((i for i, p in enumerate(remaining) if set(g) <= p), None)
        if hit is None:
            return False
        remaining.pop(hit)
    return True


def load_questions(path: Path = HERE / "questions.jsonl") -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-gold", action="store_true", help="only verify the gold queries execute")
    ap.add_argument("--out", default=str(HERE / "report.json"))
    args = ap.parse_args()

    settings = get_settings()
    engine = make_engine(settings.database_url)
    questions = load_questions()

    if args.check_gold:
        for q in questions:
            df = run_query(engine, q["gold_sql"])
            print(f"{q['id']}: {len(df)} row(s) OK")
        return

    from t2sql.llm import make_chat_model
    from t2sql.pipeline import TextToSQL

    docs = build_schema_cards(engine, settings.db_schema) + load_glossary(settings.docs_dir)
    pipeline = TextToSQL(engine, Retriever(docs), make_chat_model(settings.llm_provider, settings.llm_model),
                         top_k=settings.top_k, max_rows=settings.max_rows,
                         max_attempts=settings.max_attempts, explain=False)

    report, correct = [], 0
    for q in questions:
        t0 = time.time()
        ans = pipeline.ask(q["question"])
        gold = run_query(engine, q["gold_sql"])
        ok = ans.ok and results_match(ans.data, gold)
        correct += ok
        report.append({"id": q["id"], "question": q["question"], "correct": ok, "attempts": ans.attempts,
                       "sql": ans.sql, "error": ans.error, "seconds": round(time.time() - t0, 2),
                       "context": [d.id for d in ans.context]})
        print(f"{'PASS' if ok else 'FAIL'} {q['id']} ({ans.attempts} attempt/s) {q['question']}")

    acc = correct / len(questions)
    Path(args.out).write_text(json.dumps({"accuracy": acc, "results": report}, indent=2), encoding="utf-8")
    print(f"\nExecution accuracy: {correct}/{len(questions)} = {acc:.0%}  (report: {args.out})")


if __name__ == "__main__":
    main()
