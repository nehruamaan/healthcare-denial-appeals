"""Corpus store: one SQLite file with FTS5 and local dense vectors.

Units are whole clauses (policy), whole criteria, and whole chart items (note
paragraphs). Hidden gold fact tags are NOT stored here, so the agent cannot see them.
"""
from __future__ import annotations
import json, re, sqlite3
import numpy as np
from ..config import DATA, DB_PATH, FROZEN, POLICIES
from ..ingest.policy_pdf import split_clauses
from ..ingest.criteria_loader import load_all

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
_model = None


def embedder():
    global _model
    if _model is None:
        from fastembed import TextEmbedding
        _model = TextEmbedding(EMBED_MODEL, cache_dir=str(DATA / "models"))
    return _model


def embed(texts: list[str]) -> np.ndarray:
    v = np.array(list(embedder().embed(texts)), dtype="float32")
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def embed_query(text: str) -> np.ndarray:
    v = np.array(list(embedder().query_embed([text])), dtype="float32")
    return (v / np.linalg.norm(v, axis=1, keepdims=True))[0]


def connect(path=DB_PATH) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


SCHEMA = """
CREATE TABLE policies(policy_key TEXT PRIMARY KEY, payer TEXT, policy_id TEXT, topic TEXT,
  pathways TEXT, lob TEXT, applies_ny INTEGER, file TEXT, tracker_row INTEGER);
CREATE TABLE policy_clauses(clause_id TEXT PRIMARY KEY, policy_key TEXT, page INTEGER, ordinal INTEGER,
  section TEXT, text TEXT, vec BLOB);
CREATE VIRTUAL TABLE policy_fts USING fts5(clause_id UNINDEXED, section, text, tokenize='porter unicode61');
CREATE TABLE criteria(criterion_id TEXT PRIMARY KEY, policy_key TEXT, pathway TEXT, grp TEXT,
  patient_fact TEXT, operator TEXT, value TEXT, unit TEXT, timing TEXT, population TEXT,
  page INTEGER, section TEXT, excerpt TEXT, status TEXT, ambiguity TEXT, raw TEXT);
CREATE TABLE criteria_groups(policy_key TEXT, grp TEXT, logic TEXT, parent TEXT, PRIMARY KEY(policy_key, grp));
CREATE TABLE not_required(policy_key TEXT, pathway TEXT, text TEXT);
CREATE TABLE chart_items(case_key TEXT, item_id TEXT, kind TEXT, date TEXT, doc_id TEXT, doc_type TEXT,
  text TEXT, vec BLOB, PRIMARY KEY(case_key, item_id));
CREATE VIRTUAL TABLE chart_fts USING fts5(case_key UNINDEXED, item_id UNINDEXED, text, tokenize='porter unicode61');
"""

_DOCTYPE = re.compile(r"\(([a-z_]+)\)")


def load_case(con, case_dir) -> None:
    """(Re)load one frozen case's chart items. Tags are deliberately dropped."""
    con.execute("DELETE FROM chart_items WHERE case_key=?", (case_dir.name,))
    con.execute("DELETE FROM chart_fts WHERE case_key=?", (case_dir.name,))
    items = json.loads((case_dir / "chart_items.json").read_text())
    doc_type: dict[str, str] = {}
    for it in items:
        if it["kind"] == "document_header":
            m = _DOCTYPE.search(it["text"])
            doc_type[it["id"]] = m.group(1) if m else ""
    vecs = embed([it["text"] for it in items])
    for it, v in zip(items, vecs):
        doc_id = it["id"].split(".")[0] if it["id"].startswith("D") else ""
        con.execute("INSERT INTO chart_items VALUES(?,?,?,?,?,?,?,?)",
                    (case_dir.name, it["id"], it["kind"], it["date"], doc_id, doc_type.get(doc_id, ""),
                     it["text"], v.tobytes()))
        con.execute("INSERT INTO chart_fts VALUES(?,?,?)", (case_dir.name, it["id"], it["text"]))


def refresh(case_ids: list[str], path=DB_PATH) -> None:
    con = connect(path)
    for c in case_ids:
        for d in FROZEN.glob(c + "__*"):
            load_case(con, d)
    con.commit(); con.close()


def build(path=DB_PATH) -> None:
    if path.exists():
        path.unlink()
    con = connect(path)
    con.executescript(SCHEMA)
    for p in POLICIES.values():
        con.execute("INSERT INTO policies VALUES(?,?,?,?,?,?,?,?,?)",
                    (p.policy_key, p.payer, p.policy_id, p.topic, ",".join(p.pathways), p.lob,
                     int(p.applies_ny), p.file, p.tracker_row))
    # policy clauses
    for key in POLICIES:
        cl = split_clauses(key)
        vecs = embed([f"{c['section']}. {c['text']}" for c in cl])
        for c, v in zip(cl, vecs):
            con.execute("INSERT INTO policy_clauses VALUES(?,?,?,?,?,?,?)",
                        (c["clause_id"], key, c["page"], c["ordinal"], c["section"], c["text"], v.tobytes()))
            con.execute("INSERT INTO policy_fts VALUES(?,?,?)", (c["clause_id"], c["section"], c["text"]))
    # criteria
    for key, d in load_all().items():
        for g, spec in d["groups"].items():
            con.execute("INSERT INTO criteria_groups VALUES(?,?,?,?)", (key, g, spec["logic"], spec.get("parent")))
        for c in d["criteria"]:
            con.execute("INSERT INTO criteria VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (c["criterion_id"], key, c["pathway"], c["group"], c.get("fact"), c.get("op"),
                         json.dumps(c.get("value")), c.get("unit"), c.get("timing"), c.get("population"),
                         c["page"], c.get("section"), c["excerpt"], c["status"], c["ambiguity"], json.dumps(c, default=str)))
        for n in d.get("not_required", []):
            con.execute("INSERT INTO not_required VALUES(?,?,?)", (key, n.get("pathway"), n["text"]))
    for case_dir in sorted(FROZEN.iterdir()):
        if case_dir.is_dir():
            load_case(con, case_dir)
    con.commit()
    n = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
         for t in ("policy_clauses", "criteria", "not_required", "chart_items")}
    print("built", path, n)
    con.close()


if __name__ == "__main__":
    build()
