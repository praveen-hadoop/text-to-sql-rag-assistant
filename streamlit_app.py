"""Streamlit UI: ask a database a question in plain English.

    streamlit run streamlit_app.py
"""
from __future__ import annotations

import streamlit as st

from t2sql.config import get_settings
from t2sql.db import friendly_dialect, make_engine
from t2sql.llm import make_chat_model
from t2sql.pipeline import TextToSQL
from t2sql.retriever import Retriever, load_glossary
from t2sql.schema import build_schema_cards

st.set_page_config(page_title="Ask your database", page_icon="🗄️", layout="wide")


@st.cache_resource(show_spinner="Reading the database schema...")
def load_pipeline():
    s = get_settings()
    engine = make_engine(s.database_url)
    docs = build_schema_cards(engine, s.db_schema) + load_glossary(s.docs_dir)
    model = make_chat_model(s.llm_provider, s.llm_model)
    pipe = TextToSQL(engine, Retriever(docs), model, top_k=s.top_k,
                     max_rows=s.max_rows, max_attempts=s.max_attempts)
    return pipe, docs, friendly_dialect(engine)


st.title("Ask your database")
st.caption("Plain-English questions → validated, read-only SQL → answer. Grounded in your schema and business definitions.")

try:
    pipeline, docs, dialect = load_pipeline()
except Exception as e:  # missing key, bad connection string, etc.
    st.error(f"Could not start: {e}")
    st.info("Check DATABASE_URL, LLM_PROVIDER and the matching API key in your .env file.")
    st.stop()

with st.sidebar:
    st.subheader("Connected")
    st.write(dialect)
    st.write(f"{sum(d.kind == 'table' for d in docs)} tables · {sum(d.kind == 'glossary' for d in docs)} glossary terms")
    st.subheader("Try")
    examples = [
        "What was total revenue in 2025?",
        "Revenue by top-level product category",
        "Which 5 products generated the most revenue?",
        "How many shipped orders came from customers in Qatar?",
        "What is the gross margin percentage on all shipped sales?",
    ]
    for ex in examples:
        if st.button(ex, use_container_width=True):
            st.session_state["q"] = ex

question = st.text_input("Your question", key="q", placeholder="e.g. Monthly revenue for 2026")

if question:
    with st.spinner("Thinking..."):
        ans = pipeline.ask(question)

    if ans.explanation:
        st.success(ans.explanation)
    if ans.error:
        st.error(ans.error)

    if ans.data is not None:
        st.dataframe(ans.data, use_container_width=True)
        numeric = ans.data.select_dtypes("number").columns
        if len(ans.data) > 1 and len(numeric) == 1 and ans.data.shape[1] == 2:
            st.bar_chart(ans.data.set_index(ans.data.columns[0]))

    with st.expander("SQL"):
        st.code(ans.sql or "-", language="sql")
        st.caption(f"Attempts: {ans.attempts}")
    with st.expander("Context retrieved for this question"):
        for d in ans.context:
            st.markdown(f"**{d.title}** · _{d.kind}_")
            st.text(d.text)
