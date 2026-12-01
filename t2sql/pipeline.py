"""Question -> retrieve context -> generate SQL -> validate -> execute -> explain.

If the database rejects the SQL, the error is fed back to the model once
(self-correction) before giving up.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd
from sqlalchemy.engine import Engine

from .db import friendly_dialect, run_query, sqlglot_dialect
from .guard import UnsafeSQLError, validate_sql
from .retriever import Retriever
from .schema import Doc

SYSTEM_PROMPT = """You are a careful analytics engineer. Write ONE {dialect} SELECT query that answers the user's question.

Rules:
- Use ONLY the tables and columns in the context below. Never invent names.
- Follow the business definitions in the context exactly.
- Read-only: SELECT (optionally WITH ... SELECT). No INSERT/UPDATE/DELETE/DDL/EXEC.
- Prefer explicit JOINs on the foreign keys shown. Give computed columns clear aliases.
- If the question cannot be answered from the context, reply exactly: CANNOT_ANSWER: <short reason>
- Reply with the SQL inside a ```sql code block and nothing else.

Context:
{context}"""

EXPLAIN_PROMPT = """Question: {question}
SQL used:
{sql}
First rows of the result (CSV):
{preview}

In 2-3 plain sentences, answer the question for a business user using these numbers.
Do not describe the SQL. If the result is empty, say so."""


@dataclass
class Answer:
    question: str
    sql: str | None = None
    data: pd.DataFrame | None = None
    explanation: str | None = None
    context: list[Doc] = field(default_factory=list)
    attempts: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.data is not None


_SQL_BLOCK = re.compile(r"```(?:sql)?\s*(.+?)```", re.DOTALL | re.IGNORECASE)


def extract_sql(reply: str) -> str:
    m = _SQL_BLOCK.search(reply)
    return (m.group(1) if m else reply).strip()


class TextToSQL:
    def __init__(self, engine: Engine, retriever: Retriever, model, *, top_k: int = 4,
                 max_rows: int = 200, max_attempts: int = 2, explain: bool = True):
        self.engine = engine
        self.retriever = retriever
        self.model = model
        self.top_k = top_k
        self.max_rows = max_rows
        self.max_attempts = max_attempts
        self.explain = explain
        self._dialect = sqlglot_dialect(engine)
        self._dialect_name = friendly_dialect(engine)

    def ask(self, question: str) -> Answer:
        ans = Answer(question=question)
        ans.context = self.retriever.search(question, k=self.top_k)
        context_text = "\n\n".join(d.text for d in ans.context)
        messages = [
            ("system", SYSTEM_PROMPT.format(dialect=self._dialect_name, context=context_text)),
            ("human", question),
        ]

        last_error = None
        while ans.attempts < self.max_attempts:
            ans.attempts += 1
            reply = self.model.invoke(messages).content
            if isinstance(reply, list):  # some providers return content parts
                reply = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in reply)
            if reply.strip().startswith("CANNOT_ANSWER"):
                ans.error = reply.strip()
                return ans
            raw_sql = extract_sql(reply)
            try:
                ans.sql = validate_sql(raw_sql, self._dialect, self.max_rows)
                ans.data = run_query(self.engine, ans.sql)
                last_error = None
                break
            except UnsafeSQLError as e:
                last_error = f"Rejected by safety guard: {e}"
            except Exception as e:  # database error -> let the model fix it
                last_error = f"Database error: {str(e).splitlines()[0][:400]}"
            ans.sql = ans.sql or raw_sql
            messages += [
                ("ai", reply),
                ("human", f"That query failed. {last_error}\nReturn a corrected query in a ```sql block."),
            ]

        if last_error:
            ans.error = last_error
            return ans

        if self.explain:
            preview = ans.data.head(15).to_csv(index=False)
            try:
                ans.explanation = self.model.invoke(
                    [("human", EXPLAIN_PROMPT.format(question=question, sql=ans.sql, preview=preview))]
                ).content
            except Exception:  # explanation is optional; the data is the answer
                ans.explanation = None
        return ans
