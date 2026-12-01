# Text-to-SQL + RAG Assistant

Ask a relational database questions in plain English and get **validated, read-only SQL**, the result table, and a short answer for a business user.

Built for the real-world version of the problem: large schemas, business terms that don't match column names ("revenue" is not `TotalDue`), and SQL that must never be able to change data.

```
question ─► retrieve relevant tables + business definitions (BM25)
         ─► LLM writes ONE SELECT, grounded only in that context
         ─► safety guard: single read-only statement, no DML/DDL/EXEC, row limit enforced
         ─► execute ─► on DB error, feed the error back and let the model fix it (1 retry)
         ─► short plain-English answer
```

**Live demo:** https://text-to-sql-rag-assistant.vercel.app (demo mode: try the example questions and the safety-guard playground)

Works with **Microsoft SQL Server** (e.g. AdventureWorksLT) or any SQLAlchemy database. Ships with a small SQLite sample that mirrors AdventureWorksLT's `SalesLT` tables, so it runs anywhere in a minute.

## Why it's built this way

| Problem in production | What this does |
|---|---|
| The whole schema doesn't fit (or confuses) the prompt | One **schema card** per table (columns, types, PK/FK, sample values); only the relevant cards are retrieved. Foreign-key neighbours are pulled in automatically so joins work. |
| Column names don't match how the business talks | A **business glossary** (`docs/*.md`) is retrieved with the schema: "revenue = sum of LineTotal on shipped orders, excluding tax and freight". |
| Generated SQL could delete or change data | `t2sql/guard.py` parses the SQL with **sqlglot** in the target dialect and rejects anything that isn't exactly one SELECT/CTE/UNION; then enforces `TOP`/`LIMIT`. Use a read-only DB login as well. |
| First attempt often has a wrong column name | The database error is returned to the model for **one self-correction**. |
| "It looks right" isn't a metric | `evals/` measures **execution accuracy**: generated and gold SQL are both run and their result sets compared. |
| Must run in locked-down / offline environments | Retrieval is BM25 (no vector DB, no embedding API). Only the LLM call leaves the machine, and the provider is swappable. |

## Quick start

```bash
git clone https://github.com/praveen-hadoop/text-to-sql-rag-assistant.git
cd text-to-sql-rag-assistant
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt   # requirements.txt alone = the lean web app

python scripts/make_demo_db.py        # builds data/demo.db (already included)
cp .env.example .env                   # add OPENAI_API_KEY (or set LLM_PROVIDER=gemini + GOOGLE_API_KEY)
streamlit run streamlit_app.py        # Streamlit UI
uvicorn main:app --reload             # or the web app + JSON API at http://localhost:8000
```

### Web app and API (`main.py`)

A FastAPI app serves a single-page UI and three endpoints, and deploys to Vercel with no extra config:

| Endpoint | Purpose |
|---|---|
| `POST /api/ask` `{"question": "..."}` | full pipeline: context, SQL, rows, explanation, attempts |
| `POST /api/guard` `{"sql": "..."}` | run any SQL through the safety guard; executes only if it passes |
| `GET /api/info` | dialect, tables, glossary terms, example questions |

Without `OPENAI_API_KEY` it runs in **demo mode**: questions are matched to the 12 reviewed examples in `evals/questions.jsonl` instead of calling a model, while retrieval, the guard and execution stay real. Set `OPENAI_API_KEY` (and optionally `OPENAI_BASE_URL` for any OpenAI-compatible endpoint) to answer any question. The bundled SQLite file is opened read-only (`mode=ro`), so the public demo cannot be modified even in theory.

Try: *"Revenue by top-level product category"*, *"Which 5 products generated the most revenue?"*, *"What is the gross margin percentage on all shipped sales?"*

### Point it at SQL Server (AdventureWorksLT)

```env
DATABASE_URL=mssql+pyodbc://readonly_user:password@localhost/AdventureWorksLT?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes
DB_SCHEMA=SalesLT
```

The guard switches to T-SQL automatically (row limits become `TOP n`). Create a dedicated login with `db_datareader` only.

## Tests and evals

```bash
pytest -q                               # 29 tests, no API key needed (scripted model)
python -m evals.run_evals --check-gold  # verify the 12 gold queries run
python -m evals.run_evals               # real model: prints execution accuracy, writes evals/report.json
```

The tests cover the safety guard (writes, DDL, multiple statements, `EXEC`, `SELECT INTO` are all rejected), retrieval (CamelCase tokenisation, glossary hits, FK neighbours) and the pipeline (happy path, self-correction after a DB error, destructive SQL blocked, `CANNOT_ANSWER` passthrough).

## Project layout

```
main.py, web/index.html   FastAPI web app + JSON API (demo mode without a key)
streamlit_app.py          Streamlit UI (answer, table, auto chart, SQL, retrieved context)
t2sql/
  schema.py               schema cards from the live database
  retriever.py            BM25 over schema cards + glossary, FK-neighbour expansion
  guard.py                sqlglot-based read-only validation + row limits
  pipeline.py             retrieve -> generate -> validate -> execute -> self-correct -> explain
  llm.py                  OpenAI / Gemini via LangChain, plus a scripted model for tests
  db.py, config.py
docs/business_glossary.md business definitions used as retrieval context
evals/                    12 questions with gold SQL + execution-accuracy runner
scripts/make_demo_db.py   deterministic AdventureWorksLT-shaped SQLite sample
tests/
```

## Roadmap

- Embedding retriever option alongside BM25, compared on the same eval set
- Column-level retrieval for very wide tables
- Query-plan cost check before execution on SQL Server
- Conversation memory for follow-up questions ("now only for Qatar")

## License

MIT. See [LICENSE](LICENSE).

---
Built by **Praveen Kumar Medipally** · SQL Server DBA moving into forward-deployed AI engineering · [LinkedIn](https://www.linkedin.com/in/praveenkumarmedipally/)
