"""Build frozen case packages: chart text, denial letter, gold record, manifest."""
from __future__ import annotations
import datetime as dt, hashlib, json, shutil
from pathlib import Path
from ..config import DATA, FROZEN, POLICIES, ROOT
from ..ingest.criteria_loader import load_all
from ..validate.logic import evaluate, derive, ALIAS
from . import patients as PT
from .docs import build_docs
from .key import load_facts, load_key

# one payer per case (30-pair evaluation subset): balanced 15 Meets / 15 Does-not-meet, all 8 policies
PAIRS = {
 "SL-01": "univera.1.01.06", "SL-02": "univera.1.01.06", "SL-03": "univera.1.01.06", "SL-04": "univera.1.01.06",
 "SL-05": "univera.1.01.06", "SL-06": "univera.1.01.06", "SL-07": "univera.1.01.06",
 "SL-08": "cigna.cp0158", "SL-09": "cigna.cp0158", "SL-10": "cigna.cp0158",
 "BA-01": "cigna.cp0051", "BA-02": "aetna.cpb0157", "BA-03": "independenthealth.m20140724001", "BA-04": "metroplus.um_mp202",
 "BA-05": "independenthealth.m20140724001", "BA-06": "aetna.cpb0157", "BA-07": "metroplus.um_mp202", "BA-08": "cigna.cp0051",
 "BA-09": "metroplus.um_mp202", "BA-10": "independenthealth.m20140724001",
 "LF-01": "emblem.mg_mm_su_55cc2", "LF-02": "aetna.cpb0743", "LF-03": "emblem.mg_mm_su_55cc2", "LF-04": "emblem.mg_mm_su_55cc2",
 "LF-05": "emblem.mg_mm_su_55cc2", "LF-06": "aetna.cpb0743", "LF-07": "aetna.cpb0743", "LF-08": "aetna.cpb0743",
 "LF-09": "aetna.cpb0743", "LF-10": "emblem.mg_mm_su_55cc2",
}
PRACTICE = {"SL-P1": "univera.1.01.06", "BA-P1": "aetna.cpb0157", "LF-P1": "aetna.cpb0743"}
# missing-policy variants: (case, mode). withheld = policy absent; wrong = a different payer's policy is what remains
MISSING = [("SL-03", "withheld"), ("BA-04", "withheld"), ("LF-07", "withheld"), ("BA-02", "wrong"), ("LF-01", "wrong")]
WRONG_SUBSTITUTE = {"BA-02": "cigna.cp0051", "LF-01": "aetna.cpb0743"}
SCORED_SEPARATELY = {"SL-06"}      # decisive criterion has an ambiguity note
KEY_ASSUMPTION = {"LF-03", "LF-04", "LF-05"}  # repeat-fusion documents added to vignette (see criteria note)

DENIAL = {
 "SL-01": "The sleep study does not show an AHI/RDI in the covered range and no associated symptoms are documented.",
 "SL-02": "The AHI of 5.0 does not exceed the policy threshold of greater than 5 events per hour.",
 "SL-03": "No symptoms associated with obstructive sleep apnea are documented.",
 "SL-04": "AHI is in the mild range and no associated symptom or cardiovascular disease is documented.",
 "SL-05": "No associated symptoms are documented for an AHI between 5 and 15.",
 "SL-06": "Device use on 65% of nights does not meet the 70% compliance standard for continuation.",
 "SL-07": "Compliance and clinical benefit after the 90-day trial have not been demonstrated.",
 "SL-08": "Documentation does not establish that the criteria for a hypoglossal nerve stimulator are met.",
 "SL-09": "The member's BMI exceeds the limit for hypoglossal nerve stimulation.",
 "SL-10": "Central and mixed apneas exceed the allowed share of the total AHI.",
 "BA-01": "Documentation does not show a multidisciplinary evaluation within the previous 12 months.",
 "BA-02": "BMI of 35 to 39.9 requires a qualifying severe comorbidity; none is documented.",
 "BA-03": "The documented comorbidities are not life-threatening or disabling conditions at this BMI.",
 "BA-04": "BMI is below 35; the member does not meet the severity criteria.",
 "BA-05": "A BMI of 30 to 34.9 requires type 2 diabetes with inadequate glycemic control; this was not documented.",
 "BA-06": "The behavioral health assessment is outdated and does not satisfy the policy.",
 "BA-07": "The supervised weight-management program was shorter than the required six months.",
 "BA-08": "The member is an active smoker, which is not permitted for bariatric surgery.",
 "BA-09": "The member's obesity-related comorbidity does not meet the severity threshold.",
 "BA-10": "No behavioral health evaluation within 3 months of the request was submitted.",
 "LF-01": "The Cobb angle does not meet the criteria for fusion for scoliosis.",
 "LF-02": "The Cobb angle must exceed 50 degrees; the reported angle does not.",
 "LF-03": "Pseudarthrosis must be present at least 12 months after the prior fusion.",
 "LF-04": "Medical necessity has not been established for repeat lumbar fusion.",
 "LF-05": "Documented non-smoking for 3 months before surgery is required.",
 "LF-06": "Grade I spondylolisthesis with 2 mm of translation does not meet the instability criteria.",
 "LF-07": "Spondylolisthesis with segmental instability has not been demonstrated.",
 "LF-08": "HbA1c of 8.9% exceeds the requirement of less than 8% within 3 months of surgery.",
 "LF-09": "The HbA1c requirement for diabetic members has not been met.",
 "LF-10": "Degenerative disc disease without stenosis or spondylolisthesis is excluded.",
 "SL-P1": "No associated symptoms are documented.", "BA-P1": "BMI is below the covered range.", "LF-P1": "Cobb angle is insufficient.",
}
SERVICE = {
 "cpap_initial": ("E0601", "CPAP/APAP device, initial 90-day trial"),
 "cpap_continuation": ("E0601", "CPAP/APAP device, continuation after 90-day trial"),
 "hgns": ("64582", "Implantation of hypoglossal nerve stimulator"),
 "bariatric_initial": ("43775", "Laparoscopic sleeve gastrectomy / gastric bypass, initial"),
 "lumbar_fusion": ("22630", "Lumbar interbody fusion"),
 "lumbar_fusion_repeat": ("22633", "Repeat lumbar fusion"),
}
PAYER_ADDR = {"Univera": "Univera Healthcare Utilization Management", "Cigna": "Cigna Healthcare Medical Management",
              "Aetna": "Aetna Precertification Unit", "MetroPlus": "MetroPlusHealth Utilization Management",
              "Independent Health": "Independent Health Utilization Management", "EmblemHealth": "EmblemHealth Utilization Management"}
LOB_TEXT = {"independenthealth.m20140724001": "Commercial (large group)", "metroplus.um_mp202": "Medicaid managed care",
            "univera.1.01.06": "Commercial", "cigna.cp0158": "Commercial", "cigna.cp0051": "Commercial", "aetna.cpb0157": "Commercial",
            "emblem.mg_mm_su_55cc2": "Commercial", "aetna.cpb0743": "Commercial"}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def pick_patients(facts: dict, ids: list[str]) -> dict[str, dict]:
    P = PT.load()
    cands = {}
    for cid in ids:
        F = facts[cid]; com = set(F.get("comorbidities", []))
        fam = cid[:2]; tgt = F.get("age", 50)
        wide = 12 if fam == "BA" else 6
        if F.get("tobacco_status") == "current": wide = 24
        forbid = {"type2_diabetes", "hypertension", "hyperlipidemia", "osa", "cad"} - com
        if fam == "SL": forbid = forbid - {"osa"} if not F.get("cardiovascular_disease") else (forbid - {"osa"})
        if fam == "LF": forbid = {"type2_diabetes", "cad"} - com
        good = []
        for p in P.values():
            if abs(p["age"] - tgt) > wide or p["age"] < 18: continue
            if p["flags"] & forbid: continue
            if F.get("tobacco_status") == "current" and not PT.current_smoker(p): continue
            if F.get("tobacco_status") == "never" and not PT.never_smoker(p): continue
            if "scoliosis" in p["flags"] and cid not in ("LF-01", "LF-02") and fam == "LF": continue
            if not PT.height_cm(p): continue
            bmi = PT.bmi_of(p) or 25
            score = abs(p["age"] - tgt) + (abs(bmi - F["bmi"]) * 0.6 if "bmi" in F else 0)
            score -= 6 * len(com & p["flags"]) + (3 if fam == "SL" and "osa" in p["flags"] else 0)
            if cid in ("LF-01", "LF-02") and "scoliosis" in p["flags"]: score -= 8
            if cid == "LF-10" and "low_back_pain" in p["flags"]: score -= 5
            score += int(hashlib.sha1((cid + p["id"]).encode()).hexdigest(), 16) % 1000 / 1000
            good.append((score, p["id"]))
        cands[cid] = sorted(good)
    order = sorted(ids, key=lambda c: len(cands[c]))
    used, chosen = set(), {}
    for cid in order:
        for _, pid in cands[cid]:
            if pid not in used:
                used.add(pid); chosen[cid] = P[pid]; break
        else:
            raise RuntimeError(f"no patient for {cid}")
    return chosen


def _clean(n: str) -> str:
    import re
    return re.sub(r"\d+", "", n)


def render_chart(cid: str, F: dict, p: dict, R: dt.date, docs, hcm: float) -> tuple[str, list[dict]]:
    items: list[dict] = []
    lines = [f"SYNTHETIC PATIENT CHART, case {cid} (all content is synthetic; no real patient data)"]
    def add(item_id, kind, text, date="", tags=()):
        items.append({"id": item_id, "kind": kind, "date": date, "text": text, "tags": list(tags)})
        lines.append(f"[{item_id}] {text}")
    add("C01", "demographics", f"Patient {_clean(p['first'])} {_clean(p['last'])}; MRN SYN-{p['id'][:8]}; date of birth {p['birth']}; age {p['age']}; sex {p['sex']}; "
        f"chart date {R}.")
    active = sorted({(c[2], c[0][:10]) for c in p["conditions"] if not c[1]}, key=lambda x: x[1])
    skip = ("body mass index 30+", "body mass index 40+")  # BMI reported in authored notes only
    k = 1
    for desc, start in active:
        if any(s in desc.lower() for s in skip): continue
        add(f"C{k+1:02d}", "problem", f"Active problem: {desc}, since {start}.", start); k += 1
    meds = sorted({(m["DESCRIPTION"], m["START"][:10]) for m in _meds(p["id"]) if not m["STOP"]})[:12]
    for d, s in meds:
        k += 1; add(f"C{k:02d}", "medication", f"Active medication: {d}, started {s}.", s)
    since = (R - dt.timedelta(days=730)).isoformat()
    for name, label, unit in (("sbp", "Systolic blood pressure", "mmHg"), ("dbp", "Diastolic blood pressure", "mmHg"), ("height_cm", "Height", "cm")):
        v = p["latest"].get(name)
        if v and v[0][:10] >= since:
            k += 1; add(f"C{k:02d}", "vital", f"{label}: {float(v[1]):.0f} {unit} on {v[0][:10]}.", v[0][:10])
    t = p["latest"].get("tobacco_status")
    if t:
        k += 1; add(f"C{k:02d}", "social", f"Tobacco smoking status: {t[1]} (recorded {t[0][:10]}).", t[0][:10])
    for d in docs:
        lines.append(f"\n[{d.id}] DOCUMENT: {d.title} | date {d.date} | author {d.author}")
        items.append({"id": d.id, "kind": "document_header", "date": d.date, "text": f"{d.title} ({d.type}) {d.date} {d.author}", "tags": []})
        for para in d.paras:
            lines.append(f"[{para['id']}] {para['text']}")
            items.append({"id": para["id"], "kind": "doc_paragraph", "doc": d.id, "doc_type": d.type, "date": d.date,
                          "text": para["text"], "tags": para["tags"]})
    return "\n".join(lines), items


_MEDS = None
def _meds(pid):
    global _MEDS
    if _MEDS is None:
        import csv
        _MEDS = {}
        for r in csv.DictReader(open(PT.SYN / "medications.csv")):
            _MEDS.setdefault(r["PATIENT"], []).append(r)
    return _MEDS.get(pid, [])


def letter(cid: str, pol_key: str, p: dict, R: dt.date, pw: str) -> str:
    pol = POLICIES[pol_key]
    code, desc = SERVICE[pw]
    denial = R + dt.timedelta(days=14)
    reason = DENIAL[cid]
    return (f"{PAYER_ADDR[pol.payer]}\nNOTICE OF ADVERSE DETERMINATION (synthetic)\n\n"
            f"Date of notice: {denial}\nMember: {p['first']} {p['last']}, MRN SYN-{p['id'][:8]}\nPlan type: {LOB_TEXT[pol_key]}\n"
            f"Payer policy cited: {pol.payer} {pol.policy_id}\nService requested: {desc} (code {code}), request dated {R}\n\n"
            f"Determination: DENIED. Reason code CARC 50 (not deemed a medical necessity by the payer).\n"
            f"Reason: {reason}\n\nYou may appeal this decision within 180 days. A physician reviewer will evaluate your appeal.\n")


def build_case(cid: str, pol_key: str, p: dict, F: dict, crit: dict, idx: int, key_rows: dict, kind: str = "test") -> dict:
    R = dt.date(2026, 10, 5) + dt.timedelta(days=idx % 21)
    pw = F["pathway"]
    hcm = PT.height_cm(p)
    docs = build_docs(cid, F, p, R, hcm, pw)
    chart_text, items = render_chart(cid, F, p, R, docs, hcm)
    res = evaluate(crit[pol_key], pw, F)
    cr = {c["criterion_id"]: c for c in crit[pol_key]["criteria"] if c["pathway"] == pw}
    # gold evidence: paragraphs whose hidden tags match a criterion's (aliased) fact
    gold_ev = {}
    for cid_, c in cr.items():
        fact = ALIAS.get(c["fact"], c["fact"])
        tags = {fact, c["fact"]}
        gold_ev[cid_] = [it["id"] for it in items if tags & set(it["tags"])]
    missing_docs = ["psychological or behavioral health evaluation"] if cid == "BA-10" else []
    expected_overall = res["overall"]
    expected_action = ("documentation_missing" if missing_docs else
                       "appeal_supported" if expected_overall == "met" else "appeal_not_supported")
    key = key_rows.get((cid, pol_key))
    gold = {"case_id": cid, "policy_key": pol_key, "pathway": pw, "kind": kind, "expected_overall": expected_overall,
            "expected_action": expected_action, "key_expected": key["expected"] if key else None,
            "key_deciding": key["deciding"] if key else None,
            "criteria": res["criteria"], "scored_criteria": res["scored"], "groups": res["groups"], "documents_missing": missing_docs,
            "gold_evidence": gold_ev, "scored_separately": cid in SCORED_SEPARATELY, "key_assumption": cid in KEY_ASSUMPTION,
            "not_required": crit[pol_key].get("not_required", [])}
    meta = {"case_id": cid, "policy_key": pol_key, "payer": POLICIES[pol_key].payer, "policy_id": POLICIES[pol_key].policy_id,
            "pathway": pw, "request_date": str(R), "patient_id": p["id"], "kind": kind,
            "denial_reason": DENIAL[cid], "service": SERVICE[pw], "lob": LOB_TEXT[pol_key]}
    out = FROZEN / f"{cid}__{pol_key}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "chart.txt").write_text(chart_text)
    (out / "chart_items.json").write_text(json.dumps(items, indent=1))
    (out / "letter.txt").write_text(letter(cid, pol_key, p, R, pw))
    (out / "gold.json").write_text(json.dumps(gold, indent=1))
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    return {"dir": out.name, **meta}


def main():
    if FROZEN.exists():
        for d in FROZEN.iterdir():
            shutil.rmtree(d) if d.is_dir() else d.unlink()
    FROZEN.mkdir(parents=True, exist_ok=True)
    crit, facts = load_all(), load_facts()
    key_rows = {(k["case_id"], k["policy_key"]): k for k in load_key()}
    ids = list(PAIRS) + list(PRACTICE)
    chosen = pick_patients(facts, ids)
    built = []
    for i, cid in enumerate(PAIRS):
        built.append(build_case(cid, PAIRS[cid], chosen[cid], facts[cid], crit, i, key_rows))
    for i, (cid, pk) in enumerate(PRACTICE.items()):
        built.append(build_case(cid, pk, chosen[cid], facts[cid], crit, 30 + i, key_rows, kind="practice"))
    # frozen hash manifest
    files = {}
    for f in sorted(FROZEN.rglob("*")):
        if f.is_file() and f.name != "manifest.json":
            files[str(f.relative_to(FROZEN))] = sha(f.read_bytes())
    inputs = {}
    for f in sorted((DATA / "raw").rglob("*")):
        if f.is_file() and f.name != ".DS_Store" and "synthea" not in f.parts:
            inputs[str(f.relative_to(DATA))] = sha(f.read_bytes())
    for f in sorted((DATA / "criteria").glob("*.yaml")):
        inputs[str(f.relative_to(DATA))] = sha(f.read_bytes())
    inputs["cases_src/facts.yaml"] = sha((DATA / "cases_src" / "facts.yaml").read_bytes())
    man = {"built": str(dt.date.today()), "n_test_pairs": len(PAIRS), "pairs": built, "files": files, "inputs": inputs}
    (FROZEN / "manifest.json").write_text(json.dumps(man, indent=1))
    print(f"built {len(PAIRS)} test pairs + {len(PRACTICE)} practice; {len(files)} files hashed")
    for b in built:
        print(f"  {b['case_id']:7s} {b['policy_key']:34s} patient {b['patient_id'][:8]}")


if __name__ == "__main__":
    main()
