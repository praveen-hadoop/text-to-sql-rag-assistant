"""Web app + JSON API for the Text-to-SQL assistant (FastAPI).

    uvicorn main:app --reload        # local
    (Vercel detects `app` in main.py automatically)

Two modes:
- Live:  OPENAI_API_KEY is set -> any question goes to the model.
         OPENAI_BASE_URL may point at any OpenAI-compatible endpoint.
- Demo:  no key -> questions are matched to the curated example set in
         evals/questions.jsonl and that reviewed SQL is used instead of a
         model. Retrieval, the safety guard and execution are all real.
"""
from __future__ import annotations

import difflib
import json
import math
import os
import re
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from t2sql.config import ROOT, get_settings
from t2sql.db import friendly_dialect, make_engine, run_query, sqlglot_dialect
from t2sql.guard import UnsafeSQLError, validate_sql
from t2sql.pipeline import TextToSQL
from t2sql.retriever import Retriever, load_glossary
from t2sql.schema import build_schema_cards

EXAMPLES_PATH = ROOT / "evals" / "questions.jsonl"
INDEX_HTML = ROOT / "web" / "index.html"
MAX_QUESTION_CHARS = 300


def _load_examples() -> list[dict]:
    with EXAMPLES_PATH.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


_STOP = set("a an the of in on for by to from do does did we our us is are was were what which who how "
             "many much me show list give tell all per each and or with that this there have has".split())


def _norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _terms(text: str) -> set[str]:
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in _norm(text).split() if w not in _STOP}


class _Reply:
    def __init__(self, content: str):
        self.content = content


class ExampleModel:
    """Offline stand-in for an LLM: answers only the curated example questions."""

    def __init__(self, examples: list[dict], cutoff: float = 0.66):
        self.examples = examples
        self.cutoff = cutoff

    def match(self, question: str) -> dict | None:
        """Best example by shared key terms (most of the question's terms must appear),
        tie-broken by overall string similarity."""
        q_terms, q_norm = _terms(question), _norm(question)
        if not q_terms:
            return None
        best, best_key = None, (0.0, 0.0)
        for ex in self.examples:
            cover = len(q_terms & _terms(ex["question"])) / len(q_terms)
            sim = difflib.SequenceMatcher(None, q_norm, _norm(ex["question"])).ratio()
            if (cover, sim) > best_key:
                best, best_key = ex, (cover, sim)
        cover, sim = best_key
        return best if (cover >= self.cutoff or sim >= 0.85) else None

    def invoke(self, messages):
        question = next((m[1] for m in reversed(messages) if m[0] == "human"), "")
        ex = self.match(question)
        if ex is None:
            return _Reply("CANNOT_ANSWER: Demo mode only answers the example questions. "
                          "Pick one of them, or set OPENAI_API_KEY to ask anything.")
        return _Reply(f"```sql\n{ex['gold_sql']}\n```")


def live_mode() -> bool:
    s = get_settings()
    return s.llm_provider.lower() == "openai" and bool(os.getenv("OPENAI_API_KEY"))


@lru_cache(maxsize=1)
def _state():
    s = get_settings()
    engine = make_engine(s.database_url)
    docs = build_schema_cards(engine, s.db_schema) + load_glossary(s.docs_dir)
    examples = _load_examples()
    if live_mode():
        from t2sql.llm import make_chat_model

        model, explain = make_chat_model(s.llm_provider, s.llm_model), True
    else:
        model, explain = ExampleModel(examples), False
    pipe = TextToSQL(engine, Retriever(docs), model, top_k=s.top_k, max_rows=s.max_rows,
                     max_attempts=s.max_attempts, explain=explain)
    return pipe, engine, docs, examples


def _rows(df, limit: int = 200) -> dict:
    df = df.head(limit)

    def clean(v):
        if v is None:
            return None
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        if hasattr(v, "item"):  # numpy scalar
            return v.item()
        return v

    return {
        "columns": [str(c) for c in df.columns],
        "rows": [[clean(v) for v in row] for row in df.itertuples(index=False, name=None)],
    }


app = FastAPI(title="Text-to-SQL RAG Assistant", version="1.0")


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=MAX_QUESTION_CHARS)


class SqlIn(BaseModel):
    sql: str = Field(min_length=1, max_length=4000)


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return INDEX_HTML.read_text(encoding="utf-8")


@app.get("/og.png", include_in_schema=False)
def og_image():
    return FileResponse(ROOT / "web" / "og.png", media_type="image/png")


@app.get("/api/info")
def info():
    pipe, engine, docs, examples = _state()
    tables = [d for d in docs if d.kind == "table"]
    return {
        "mode": "live" if live_mode() else "demo",
        "dialect": friendly_dialect(engine),
        "tables": [d.title for d in tables],
        "glossary_terms": [d.title for d in docs if d.kind == "glossary"],
        "examples": [e["question"] for e in examples],
        "max_rows": pipe.max_rows,
    }


@app.post("/api/ask")
def ask(body: AskIn):
    pipe, *_ = _state()
    ans = pipe.ask(body.question.strip())
    out = {
        "question": ans.question,
        "mode": "live" if live_mode() else "demo",
        "ok": ans.ok,
        "sql": ans.sql,
        "error": ans.error,
        "attempts": ans.attempts,
        "explanation": ans.explanation,
        "context": [{"title": d.title, "kind": d.kind, "text": d.text} for d in ans.context],
    }
    if ans.data is not None:
        out.update(_rows(ans.data))
    return out


@app.post("/api/guard")
def guard(body: SqlIn):
    """Run any SQL through the safety guard; execute it only if it passes."""
    pipe, engine, *_ = _state()
    try:
        safe = validate_sql(body.sql, sqlglot_dialect(engine), pipe.max_rows)
    except UnsafeSQLError as e:
        return {"allowed": False, "reason": str(e)}
    try:
        data = run_query(engine, safe)
    except Exception as e:
        return {"allowed": True, "sql": safe, "error": str(e).splitlines()[0][:300]}
    return {"allowed": True, "sql": safe, **_rows(data)}


@app.get("/api/health")
def health():
    return {"status": "ok"}
