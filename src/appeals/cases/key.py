"""Parse the answer-key workbook and cross-check it against the criteria engine."""
from __future__ import annotations
import yaml, openpyxl
from ..config import RAW, DATA, POLICIES
from ..ingest.criteria_loader import load_all
from ..validate.logic import evaluate

PAYER_TO_POLICY = {("Univera", "1.01.06"): "univera.1.01.06", ("Cigna", "CP 0158"): "cigna.cp0158",
    ("Cigna", "CP 0051"): "cigna.cp0051", ("Aetna", "CPB 0157"): "aetna.cpb0157",
    ("MetroPlus", "UM-MP202"): "metroplus.um_mp202", ("Independent Health", "M20140724001"): "independenthealth.m20140724001",
    ("EmblemHealth", "MG.MM.SU.55cC2"): "emblem.mg_mm_su_55cc2", ("Aetna", "CPB 0743"): "aetna.cpb0743"}


def load_key() -> list[dict]:
    wb = openpyxl.load_workbook(RAW / "cases" / "test_cases.xlsx", data_only=True)
    cases = {r[0]: {"topic": r[1], "request": r[2], "facts_text": r[3], "tests": r[4]}
             for r in wb["Cases"].iter_rows(min_row=2, values_only=True) if r[0]}
    rows = []
    for r in wb["Expected answers"].iter_rows(min_row=2, values_only=True):
        if not r[0]: continue
        rows.append({"case_id": r[0], "payer": r[1], "policy": r[2], "expected": r[3],
                     "deciding": r[4], "tracker_row": r[5], "policy_key": PAYER_TO_POLICY[(r[1], r[2])],
                     **{"case_" + k: v for k, v in cases[r[0]].items()}})
    return rows


def load_facts() -> dict:
    return yaml.safe_load((DATA / "cases_src" / "facts.yaml").read_text())["cases"]


if __name__ == "__main__":
    crit, facts, key = load_all(), load_facts(), load_key()
    mism = 0
    for k in key:
        f = facts[k["case_id"]]
        pw = f["pathway"]
        if pw not in {c["pathway"] for c in crit[k["policy_key"]]["criteria"]}:
            print("NO PATHWAY", k["case_id"], k["policy_key"], pw); mism += 1; continue
        res = evaluate(crit[k["policy_key"]], pw, f)
        got = "Meets criteria" if res["overall"] == "met" else "Does not meet criteria"
        ok = got == k["expected"]
        if not ok:
            mism += 1
            bad = {c: s for c, s in res["criteria"].items() if s != "met"}
            print(f"MISMATCH {k['case_id']} x {k['policy_key']}: key={k['expected']} engine={res['overall']}  non-met={bad}")
    print(f"\n{len(key)} key rows, {mism} mismatches")
