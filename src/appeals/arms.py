"""The two arms. Same schema, same model, same chart IDs; they differ only in how context is built."""
from __future__ import annotations
import json
from pathlib import Path
from .config import FROZEN, POLICIES
from .schemas import AppealOutput
from .prompts import frozen as P
from .ingest.policy_pdf import full_text, extract_pages
from .retrieval import search, store
from .validate import citations
from .validate.logic import _combine, MET, NOT_MET, UNKNOWN
from .llm.gemini import CallResult

ACTION = {MET: "appeal_supported", NOT_MET: "appeal_not_supported", UNKNOWN: "documentation_missing"}


def _load(case_key: str):
    d = FROZEN / case_key
    return d, (d / "letter.txt").read_text(), (d / "chart.txt").read_text(), json.loads((d / "chart_items.json").read_text())


def _parse(res: CallResult) -> dict | None:
    try:
        return AppealOutput.model_validate_json(res.text).model_dump()
    except Exception:
        return None


def _usage(res: CallResult) -> dict:
    return {"prompt_tokens": res.prompt_tokens, "output_tokens": res.output_tokens, "thinking_tokens": res.thinking_tokens,
            "latency_s": res.latency_s, "model": res.model, "attempts": res.attempts}


def run_baseline(client, case_key: str, policy_key: str | None) -> dict:
    """policy_key: the policy supplied (None = withheld; may differ from the one cited = wrong policy)."""
    d, letter, chart, items = _load(case_key)
    if policy_key:
        p = POLICIES[policy_key]
        label, text = f"{p.payer} {p.policy_id}", full_text(policy_key)
    else:
        label, text = "NOT PROVIDED", "No policy document was provided."
    res = client.generate(P.BASELINE_SYSTEM, P.baseline_user(letter, label, text, chart), AppealOutput)
    out = _parse(res)
    val = citations.validate(out, {i["id"]: i["text"] for i in items}, extract_pages(policy_key) if policy_key else None) if out else None
    return {"arm": "baseline", "case_key": case_key, "policy_supplied": policy_key, "output": out, "validation": val,
            "usage": _usage(res), "raw": None if out else res.text}


def _checklist(crit: dict, passages: dict, hints: dict) -> str:
    lines = []
    for c in crit["criteria"]:
        cid = c["criterion_id"]
        lines.append(f"- {cid} [group {c['grp']}; {crit['groups'][c['grp']]['logic']} of group]: {c['excerpt']!r} "
                     f"(fact: {c['patient_fact']} {c['operator']} {json.loads(c['value'])} {c['unit'] or ''}; timing: {c['timing'] or 'n/a'}; policy page {c['page']})")
        for ps in passages[cid]:
            lines.append(f"    policy passage {ps['id']} (p{ps['page']}): {ps['text'][:400]}")
        lines.append(f"    suggested chart items: {', '.join(hints.get(cid, [])) or 'none'}")
    lines.append("Group logic: " + "; ".join(f"{g}={s['logic']}" for g, s in crit["groups"].items()))
    return "\n".join(lines)


def _chart_text(items: list[dict]) -> str:
    out = []
    for it in items:
        if it["kind"] == "document_header":
            out.append(f"\n[{it['item_id']}] {it['text']}")
        else:
            out.append(f"[{it['item_id']}] {it['text']}")
    return "\n".join(out)


def tree_overall(crit: dict, pathway: str, statuses: dict[str, str]) -> str:
    groups = {g: s for g, s in crit["groups"].items() if g.startswith(pathway + ".")}
    by_group: dict[str, list[str]] = {}
    for c in crit["criteria"]:
        by_group.setdefault(c["grp"], []).append(statuses.get(c["criterion_id"], UNKNOWN))
    kids: dict[str, list[str]] = {}
    for g, s in groups.items():
        if s.get("parent"): kids.setdefault(s["parent"], []).append(g)
    def gs(g): return _combine(groups[g]["logic"], by_group.get(g, []) + [gs(k) for k in kids.get(g, [])])
    return gs(f"{pathway}.ROOT")


def run_agent(client, case_key: str, available: list[str], con=None) -> dict:
    d, letter, chart, items = _load(case_key)
    con = con or store.connect()
    parsed = search.parse_request(letter)
    key = search.policy_gate(parsed, available)
    if key is None or not parsed["pathway"]:
        out = {"action": "cannot_decide", "overall": UNKNOWN, "criteria": [], "missing_documents": ["The cited payer policy"],
               "letter": "", "rationale": f"The policy cited ({parsed['cited']}) is not in the verified policy library; no decision was attempted."}
        return {"arm": "agent", "case_key": case_key, "policy_supplied": None, "output": out, "validation": None,
                "usage": {"prompt_tokens": 0, "output_tokens": 0, "thinking_tokens": 0, "latency_s": 0.0, "model": "none", "attempts": 0},
                "gate": "CANNOT_DECIDE"}
    crit = search.fetch_criteria(con, key, parsed["pathway"])
    passages = {c["criterion_id"]: search.policy_passages(con, key, f"{c['patient_fact'].replace('_',' ')} {c['excerpt']}", k=2, page=c["page"])
                for c in crit["criteria"]}
    ev = search.chart_evidence(con, case_key, crit["criteria"])
    p = POLICIES[key]
    res = client.generate(P.AGENT_SYSTEM, P.agent_user(letter, f"{p.payer} {p.policy_id}", _checklist(crit, passages, ev["hints"]),
                                                        _chart_text(ev["items"]), parsed["request_date"]), AppealOutput)
    out = _parse(res)
    val = None
    if out:
        ids = {c["criterion_id"] for c in crit["criteria"]}
        val = citations.validate(out, {i["id"]: i["text"] for i in items}, extract_pages(key), allowed_ids=ids)
        st = {c["criterion_id"]: c["status"] for c in out["criteria"] if c["criterion_id"] in ids}
        code_overall = tree_overall(crit, parsed["pathway"], st)
        out["model_action"] = out["action"]
        out["overall"], out["action"] = code_overall, ACTION[code_overall]   # logic in code, not in the model
    return {"arm": "agent", "case_key": case_key, "policy_supplied": key, "output": out, "validation": val,
            "usage": _usage(res), "raw": None if out else res.text}
