"""Deterministic criteria evaluation: operators, ALL/ANY group logic, statuses.

Statuses: met | not_met | not_enough_information.
The LLM never decides group logic; arms report per-criterion statuses and this
module combines them. It is also used to derive gold labels from authored facts.
"""
from __future__ import annotations
from typing import Any

MET, NOT_MET, UNKNOWN = "met", "not_met", "not_enough_information"

# Criteria vocabularies differ by payer; canonical facts are aliased here.
ALIAS = {
    "bmi_before_preop_program": "bmi",
    "ahi_or_rdi": "ahi", "ahi_psg": "ahi", "ahi_or_rdi_psg": "ahi",
    "diabetes_mellitus": "type2_diabetes",
}


def derive(f: dict[str, Any]) -> dict[str, Any]:
    """Expand a case's canonical facts into policy-specific fact names."""
    d = dict(f)
    com = set(d.get("comorbidities", []))
    for name in ("type2_diabetes", "hyperlipidemia", "cad", "mash", "nash", "osa",
                 "hypertension", "serious_cardiopulmonary_condition"):
        d.setdefault(name, name in com)
    d["osa_diagnosed"] = d["osa"]
    agents = d.get("hypertension_agents", 0) if d["hypertension"] else 0
    uncontrolled = bool(d.get("hypertension_uncontrolled", False))
    d["refractory_hypertension_3_agents"] = uncontrolled and agents >= 3
    d["medically_refractory_hypertension"] = uncontrolled and agents >= 1
    ahi = d.get("ahi") if d["osa"] else None
    d["clinically_significant_osa"] = bool(d["osa"] and ahi is not None and ahi >= 15)
    d["severe_sleep_apnea"] = bool(d["osa"] and ahi is not None and ahi >= 30)
    if "ahi" not in d:
        d["ahi"] = ahi if d["osa"] else 0          # no OSA documented -> no qualifying AHI
    d["coronary_heart_disease_objective"] = d["cad"]
    d["cad_with_surgical_intervention"] = bool(d.get("cad_intervention", False))
    d["mash"] = d["mash"] or d["nash"]
    d["obesity_related_comorbidity"] = bool(
        d["type2_diabetes"] or d["hyperlipidemia"] or d["osa"] or uncontrolled or d["cad"] or d["mash"])
    d["type2_diabetes_inadequate_control_despite_optimized_care"] = bool(
        d["type2_diabetes"] and d.get("hba1c", 0) >= 7.5 and d.get("diabetes_optimized_care", False))
    # surgery-specific
    bmi = d.get("bmi")
    d["spondylolisthesis_with_instability_on_imaging"] = bool(
        d.get("meyerding_grade", 0) >= 2 or d.get("translation_mm", 0) >= 4 or d.get("angular_motion_deg", 0) >= 10)
    d["dynamic_translation_mm_or_angular_motion_degrees"] = {
        "translation_mm": d.get("translation_mm", 0), "angular_degrees": d.get("angular_motion_deg", 0)}
    d["spondylolisthesis_on_imaging"] = bool(d.get("meyerding_grade", 0) >= 1)
    d["instability_on_imaging"] = d["spondylolisthesis_with_instability_on_imaging"]
    d["hba1c_percent_within_3_months"] = d.get("hba1c") if d["type2_diabetes"] else None
    d["diabetic"] = d["type2_diabetes"]
    smoker = d.get("tobacco_status") == "current"
    never = d.get("tobacco_status") == "never"
    d["documented_nonsmoking_months_before_surgery"] = 120 if never else (0 if smoker else d.get("nonsmoking_months", 0))
    d["nicotine_free_weeks_before_surgery"] = 520 if never else (0 if smoker else d.get("nicotine_free_weeks", 0))
    d["nicotine_use_within_past_year"] = smoker
    d["tobacco_abstinent_weeks_before_procedure"] = d["nicotine_free_weeks_before_surgery"]
    d["history_of_substance_abuse"] = bool(d.get("substance_history", False))
    d["fusion_for_degenerative_disc_disease_only"] = bool(d.get("ddd_only", False))
    d["sole_condition_is_ddd_without_stenosis_or_listhesis"] = bool(d.get("ddd_only", False))
    d["sole_condition_is_chronic_nonspecific_low_back_pain"] = bool(d.get("cnlbp_only", False))
    d["cobb_angle_idiopathic_scoliosis"] = d.get("cobb_angle")
    d["months_since_fusion"] = d.get("months_since_initial_fusion")
    return d


def _cmp(op: str, actual: Any, want: Any) -> bool | None:
    if actual is None:
        return None
    if op == "present":
        return bool(actual) is bool(want)
    if op == "==":
        return actual == want
    if op == "in":
        return actual in want
    if op == "between":
        return want[0] <= actual <= want[1]
    if op == "any>=":
        return any(actual.get(k.replace("angular_degrees", "angular_degrees"), 0) >= v for k, v in want.items())
    return {">=": actual >= want, ">": actual > want, "<=": actual <= want, "<": actual < want}[op]


def eval_criterion(c: dict, facts: dict) -> str:
    fact = ALIAS.get(c["fact"], c["fact"])
    r = _cmp(c["op"], facts.get(fact), c["value"])
    return UNKNOWN if r is None else (MET if r else NOT_MET)


def _combine(logic: str, statuses: list[str]) -> str:
    if not statuses:
        return MET
    if logic == "ALL":
        if NOT_MET in statuses: return NOT_MET
        return UNKNOWN if UNKNOWN in statuses else MET
    if MET in statuses: return MET
    return UNKNOWN if UNKNOWN in statuses else NOT_MET


def evaluate(policy_crit: dict, pathway: str, canonical_facts: dict) -> dict:
    facts = derive(canonical_facts)
    crits = [c for c in policy_crit["criteria"] if c["pathway"] == pathway]
    groups = {g: s for g, s in policy_crit["groups"].items() if g.startswith(pathway + ".")}
    leaf = {c["criterion_id"]: eval_criterion(c, facts) for c in crits}
    by_group: dict[str, list[str]] = {}
    for c in crits:
        by_group.setdefault(c["group"], []).append(leaf[c["criterion_id"]])
    children: dict[str, list[str]] = {}
    for g, s in groups.items():
        if "parent" in s:
            children.setdefault(s["parent"], []).append(g)

    def gstatus(g: str) -> str:
        sts = list(by_group.get(g, [])) + [gstatus(ch) for ch in children.get(g, [])]
        return _combine(groups[g]["logic"], sts)

    root = f"{pathway}.ROOT"
    overall = gstatus(root)

    def overall_with(cid: str, status: str) -> str:
        saved = leaf[cid]; leaf[cid] = status
        by_group.clear()
        for c in crits:
            by_group.setdefault(c["group"], []).append(leaf[c["criterion_id"]])
        out = gstatus(root); leaf[cid] = saved
        return out

    scored = []
    for c in crits:
        cid = c["criterion_id"]
        if leaf[cid] != UNKNOWN:
            scored.append(cid)          # known fact: the arm must classify it correctly
        elif overall_with(cid, MET) != overall or overall_with(cid, NOT_MET) != overall:
            scored.append(cid)          # unknown but decisive: the arm must say information is missing
    by_group.clear()
    for c in crits:
        by_group.setdefault(c["group"], []).append(leaf[c["criterion_id"]])
    return {"overall": overall, "criteria": leaf, "scored": scored, "groups": {g: gstatus(g) for g in groups}}
