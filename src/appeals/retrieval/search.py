"""Retrieval: request parsing, policy gate, exact criteria fetch, hybrid passage and chart search.

Order matters: deterministic SQL filters decide WHAT is eligible; BM25 + dense (fused by RRF)
only rank WITHIN the eligible set. Nothing is truncated to top-k when building the context.
"""
from __future__ import annotations
import json, re
import numpy as np
from ..config import POLICIES, PAYER_ALIASES
from . import store

RRF_K = 60

# ---- request parsing (rules + alias tables; no LLM) -------------------------------------------
_PATHWAY_RULES = [
    (r"hypoglossal", "hgns"),
    (r"repeat lumbar fusion|revision", "lumbar_fusion_repeat"),
    (r"lumbar .*fusion", "lumbar_fusion"),
    (r"gastrectomy|gastric bypass|bariatric", "bariatric_initial"),
    (r"cpap.*(continu|ongoing|replace)", "cpap_continuation"),
    (r"cpap|bipap|e0601", "cpap_initial"),
]


def parse_request(letter: str) -> dict:
    def line(label):
        m = re.search(rf"^{label}:\s*(.+)$", letter, re.M | re.I)
        return m.group(1).strip() if m else ""
    cited, service = line("Payer policy cited"), line("Service requested")
    pathway = next((p for rx, p in _PATHWAY_RULES if re.search(rx, service, re.I)), None)
    return {"cited": cited, "service": service, "pathway": pathway,
            "plan_type": line("Plan type"), "request_date": (re.search(r"request dated (\d{4}-\d{2}-\d{2})", service) or [None, ""])[1],
            "reason": line("Reason")}


def policy_gate(parsed: dict, available: list[str]) -> str | None:
    """Return the policy_key the letter cites IF it is in `available`; else None. No fallback."""
    cited = parsed["cited"].lower().replace(" ", "")
    for key in available:
        p = POLICIES[key]
        if p.policy_id.lower().replace(" ", "") in cited and any(
                a in parsed["cited"].lower() for a, canon in PAYER_ALIASES.items() if canon == p.payer):
            return key
    return None


# ---- criteria (exact SQL) ---------------------------------------------------------------------
def fetch_criteria(con, policy_key: str, pathway: str) -> dict:
    rows = con.execute("SELECT * FROM criteria WHERE policy_key=? AND pathway=? ORDER BY rowid", (policy_key, pathway)).fetchall()
    groups = con.execute("SELECT grp,logic,parent FROM criteria_groups WHERE policy_key=?", (policy_key,)).fetchall()
    nr = con.execute("SELECT text FROM not_required WHERE policy_key=? AND (pathway=? OR pathway IS NULL)", (policy_key, pathway)).fetchall()
    return {"criteria": [dict(r) for r in rows], "groups": {g["grp"]: dict(g) for g in groups},
            "not_required": [r["text"] for r in nr]}


# ---- hybrid ranking ---------------------------------------------------------------------------
def _fts_query(text: str) -> str:
    toks = [t for t in re.findall(r"[A-Za-z0-9]+", text) if len(t) > 2]
    return " OR ".join(dict.fromkeys(toks)) or "x"


def _rrf(*ranked: list[str]) -> list[tuple[str, float]]:
    score: dict[str, float] = {}
    for r in ranked:
        for i, k in enumerate(r):
            score[k] = score.get(k, 0) + 1 / (RRF_K + i + 1)
    return sorted(score.items(), key=lambda kv: -kv[1])


def policy_passages(con, policy_key: str, query: str, k: int = 3, page: int | None = None) -> list[dict]:
    """Hybrid search INSIDE one policy. Exact page/section lookup first when the criterion carries one."""
    bm = [r["clause_id"] for r in con.execute(
        "SELECT clause_id FROM policy_fts WHERE policy_fts MATCH ? AND clause_id LIKE ? ORDER BY bm25(policy_fts) LIMIT 30",
        (_fts_query(query), f"POL:{policy_key}#%"))]
    rows = con.execute("SELECT clause_id,page,section,text,vec FROM policy_clauses WHERE policy_key=?", (policy_key,)).fetchall()
    q = store.embed_query(query)
    mat = np.stack([np.frombuffer(r["vec"], dtype="float32") for r in rows])
    order = np.argsort(-(mat @ q))[:30]
    dense = [rows[i]["clause_id"] for i in order]
    exact = [r["clause_id"] for r in rows if page and r["page"] == page][:5]
    fused = _rrf(exact, bm, dense)[:k]
    by_id = {r["clause_id"]: r for r in rows}
    return [{"id": cid, "page": by_id[cid]["page"], "section": by_id[cid]["section"], "text": by_id[cid]["text"], "score": s}
            for cid, s in fused]


# ---- chart evidence: metadata filter, then hybrid rank ----------------------------------------
_FACT_DOCS = [  # patient_fact regex -> allowed doc types (metadata pre-filter)
    (r"^(ahi|sleep_test|central|complete_concentric|clinically_significant_osa|severe_sleep|osa|symptoms_resolved)", {"sleep_study", "dise_report", "clinic_note", "pap_download"}),
    (r"pap_|ahi_improved", {"pap_download", "pap_history", "clinic_note", "sleep_study"}),
    (r"dise|concentric", {"dise_report", "clinic_note"}),
    (r"psych|mental|behavioral_health|substance", {"psych_eval", "clinic_note", "surgeon_consult"}),
    (r"nutrition", {"nutrition_eval", "weight_program", "surgeon_consult"}),
    (r"program|weight|multidisciplinary|behavioral_program", {"weight_program", "nutrition_eval", "surgeon_consult", "clinic_note"}),
    (r"cobb|spondylo|meyerding|instability|stenosis|pars|translation|pseudarthrosis|hardware|imaging", {"imaging", "surgeon_consult"}),
    (r"conservative|pt_|functional|claudication|radicul|pain|neuro", {"pt_summary", "surgeon_consult", "clinic_note", "imaging"}),
]
STRUCTURED_KINDS = ("demographics", "problem", "vital", "social", "medication", "observation", "procedure")


def allowed_doc_types(fact: str) -> set[str] | None:
    for rx, types in _FACT_DOCS:
        if re.search(rx, fact or ""):
            return types
    return None  # no filter known: do not guess, keep all


def chart_evidence(con, case_key: str, criteria: list[dict], per_criterion: int = 4) -> dict:
    """Return {'items': ordered whole-chart slice, 'hints': {criterion_id: [item ids]}}.

    Slice = all structured items + every paragraph of any document type eligible for at least
    one criterion (whole documents, no top-k cut). Hints are hybrid-ranked inside the filter."""
    items = [dict(r) for r in con.execute("SELECT * FROM chart_items WHERE case_key=? ORDER BY rowid", (case_key,))]
    eligible: set[str] = set()
    unfiltered = False
    per_fact = {}
    for c in criteria:
        t = allowed_doc_types(c["patient_fact"])
        per_fact[c["criterion_id"]] = t
        if t is None:
            unfiltered = True
        else:
            eligible |= t
    keep = []
    for it in items:
        if it["kind"] in ("document_header", "doc_paragraph"):
            if unfiltered or it["doc_type"] in eligible:
                keep.append(it)
        else:
            keep.append(it)
    paras = [i for i in keep if i["kind"] == "doc_paragraph"]
    hints: dict[str, list[str]] = {}
    if paras:
        mat = np.stack([np.frombuffer(p["vec"], dtype="float32") for p in paras])
        ids = [p["item_id"] for p in paras]
        for c in criteria:
            q = f"{c['patient_fact'].replace('_', ' ')} {c['excerpt']}"
            allowed = per_fact[c["criterion_id"]]
            idx = [i for i, p in enumerate(paras) if allowed is None or p["doc_type"] in allowed]
            if not idx:
                hints[c["criterion_id"]] = []; continue
            sims = mat[idx] @ store.embed_query(q)
            dense = [ids[idx[j]] for j in np.argsort(-sims)[:15]]
            bm = [r["item_id"] for r in con.execute(
                "SELECT item_id FROM chart_fts WHERE chart_fts MATCH ? AND case_key=? ORDER BY bm25(chart_fts) LIMIT 15",
                (_fts_query(q), case_key)) if r["item_id"] in {ids[i] for i in idx}]
            hints[c["criterion_id"]] = [k for k, _ in _rrf(bm, dense)[:per_criterion]]
    return {"items": keep, "hints": hints}
