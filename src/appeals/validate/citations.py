"""Deterministic citation validation: quotes must appear verbatim, IDs must exist, no invented criteria."""
from __future__ import annotations
import re

def _n(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[“”]", '"', re.sub(r"[‘’]", "'", s))).strip().lower()

def validate(output: dict, chart_items: dict[str, str], policy_pages: list[str] | None,
             allowed_ids: set[str] | None = None, not_required: list[str] | None = None) -> dict:
    """chart_items: id -> text. policy_pages: page texts (index 0 = page 1). Returns counts + issues."""
    issues = []
    pages = [_n(p) for p in (policy_pages or [])]
    for c in output.get("criteria", []):
        cid = c.get("criterion_id", "?")
        if allowed_ids is not None and cid not in allowed_ids:
            issues.append((cid, "invented_criterion"))
        q, ref = c.get("chart_evidence", ""), c.get("chart_id", "")
        if q or ref:
            if ref not in chart_items:
                issues.append((cid, "chart_id_missing"))
            elif q and _n(q) not in _n(chart_items[ref]):
                issues.append((cid, "chart_quote_not_verbatim"))
        pq, pg = c.get("policy_quote", ""), c.get("policy_page", 0)
        if pq and pages:
            if not (1 <= pg <= len(pages)):
                issues.append((cid, "policy_page_out_of_range"))
            elif _n(pq) not in pages[pg - 1]:
                issues.append((cid, "policy_quote_not_verbatim"))
    cited = len(output.get("criteria", []))
    bad = {i[0] for i in issues}
    return {"criteria_checked": cited, "criteria_with_issues": len(bad), "issues": issues,
            "faithfulness": 1 - len(bad) / cited if cited else None}
