"""Turn a live database schema into small text documents ("schema cards").

One card per table: columns with types, primary key, foreign keys and a few
sample values. Cards are what the retriever searches, so the prompt only
carries the tables that matter for the question instead of the whole schema.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import inspect, select, table, column
from sqlalchemy.engine import Engine


@dataclass
class Doc:
    id: str          # e.g. "table:SalesLT.Customer" or "glossary:Revenue"
    title: str
    text: str
    kind: str        # "table" or "glossary"


def _qualified(schema: str | None, name: str) -> str:
    return f"{schema}.{name}" if schema else name


def build_schema_cards(engine: Engine, schema: str | None = None, sample_rows: int = 3) -> list[Doc]:
    insp = inspect(engine)
    cards: list[Doc] = []
    for tname in sorted(insp.get_table_names(schema=schema)):
        qname = _qualified(schema, tname)
        cols = insp.get_columns(tname, schema=schema)
        pk = insp.get_pk_constraint(tname, schema=schema).get("constrained_columns") or []
        fks = insp.get_foreign_keys(tname, schema=schema)

        samples = _sample_values(engine, schema, tname, [c["name"] for c in cols], sample_rows)

        lines = [f"Table {qname}", "Columns:"]
        for c in cols:
            flags = []
            if c["name"] in pk:
                flags.append("PK")
            if not c.get("nullable", True):
                flags.append("NOT NULL")
            sample = samples.get(c["name"])
            sample_txt = f" e.g. {sample}" if sample else ""
            flag_txt = f" [{', '.join(flags)}]" if flags else ""
            lines.append(f"  - {c['name']} {c['type']}{flag_txt}{sample_txt}")
        for fk in fks:
            ref = _qualified(fk.get("referred_schema") or schema, fk["referred_table"])
            lines.append(
                f"Foreign key: ({', '.join(fk['constrained_columns'])}) -> "
                f"{ref}({', '.join(fk['referred_columns'])})"
            )
        cards.append(Doc(id=f"table:{qname}", title=qname, text="\n".join(lines), kind="table"))
    return cards


def _sample_values(engine: Engine, schema: str | None, tname: str, colnames: list[str], n: int) -> dict[str, str]:
    """A few distinct example values per column; helps the model pick the right filters."""
    out: dict[str, str] = {}
    try:
        t = table(tname, *[column(c) for c in colnames], schema=schema)
        with engine.connect() as conn:
            rows = conn.execute(select(t).limit(n)).fetchall()
        for i, c in enumerate(colnames):
            vals = []
            for r in rows:
                v = r[i]
                if v is None:
                    continue
                s = str(v)
                if len(s) > 30:
                    s = s[:27] + "..."
                if s not in vals:
                    vals.append(s)
            if vals:
                out[c] = ", ".join(vals)
    except Exception:  # sampling is best-effort; permissions may block it
        pass
    return out
