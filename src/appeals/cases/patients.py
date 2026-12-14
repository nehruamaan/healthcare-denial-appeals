"""Profile Synthea patients and pick base charts for each vignette."""
from __future__ import annotations
import csv, datetime as dt, functools
from collections import defaultdict
from ..config import RAW

SYN = RAW / "synthea"
AS_OF = dt.date(2026, 12, 1)

LOINC = {"39156-5": "bmi", "4548-4": "hba1c", "72166-2": "tobacco_status", "8480-6": "sbp",
         "8462-4": "dbp", "29463-7": "weight_kg", "8302-2": "height_cm"}
COND_FLAGS = {
    "type2_diabetes": ("diabetes mellitus type 2",),
    "hypertension": ("essential hypertension",),
    "hyperlipidemia": ("hyperlipidemia",),
    "osa": ("sleep apnea",),
    "cad": ("coronary", "myocardial infarction", "heart failure"),
    "scoliosis": ("scoliosis",),
    "low_back_pain": ("chronic low back pain",),
    "prediabetes": ("prediabetes",),
}


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s[:10])


@functools.lru_cache(maxsize=1)
def load() -> dict:
    pts = {r["Id"]: r for r in csv.DictReader(open(SYN / "patients.csv"))}
    prof = {}
    for pid, r in pts.items():
        if r["DEATHDATE"]:
            continue
        b = _d(r["BIRTHDATE"])
        age = AS_OF.year - b.year - ((AS_OF.month, AS_OF.day) < (b.month, b.day))
        prof[pid] = {"id": pid, "birth": b, "age": age, "sex": r["GENDER"], "first": r["FIRST"], "last": r["LAST"],
                     "race": r["RACE"], "city": r["CITY"], "flags": set(), "latest": {}, "conditions": [], "obs": []}
    for r in csv.DictReader(open(SYN / "conditions.csv")):
        p = prof.get(r["PATIENT"])
        if not p: continue
        desc = r["DESCRIPTION"].lower()
        active = not r["STOP"]
        p["conditions"].append((r["START"], r["STOP"], r["DESCRIPTION"]))
        for flag, keys in COND_FLAGS.items():
            if active and any(k in desc for k in keys):
                p["flags"].add(flag)
        if active and "smokes tobacco daily" in desc:
            p["flags"].add("smoker_daily")
    for r in csv.DictReader(open(SYN / "observations.csv")):
        p = prof.get(r["PATIENT"])
        name = LOINC.get(r["CODE"])
        if not p or not name: continue
        p["obs"].append((r["DATE"], name, r["VALUE"], r["UNITS"], r["DESCRIPTION"]))
        cur = p["latest"].get(name)
        if cur is None or r["DATE"] > cur[0]:
            p["latest"][name] = (r["DATE"], r["VALUE"])
    return prof


def bmi_of(p) -> float | None:
    v = p["latest"].get("bmi")
    return float(v[1]) if v else None


def height_cm(p) -> float | None:
    v = p["latest"].get("height_cm")
    return float(v[1]) if v else None


def current_smoker(p) -> bool:
    t = p["latest"].get("tobacco_status")
    return bool(t and "smokes tobacco daily" in t[1].lower()) or "smoker_daily" in p["flags"]


def never_smoker(p) -> bool:
    t = p["latest"].get("tobacco_status")
    return bool(t and "never" in t[1].lower())


if __name__ == "__main__":
    P = load()
    print(len(P), "living patients")
    import collections
    print("smokers:", [(p["id"][:8], p["age"]) for p in P.values() if current_smoker(p)])
    clean = [p for p in P.values() if not (p["flags"] & {"type2_diabetes", "hypertension", "hyperlipidemia", "osa", "cad", "low_back_pain"}) and never_smoker(p) and 30 <= p["age"] <= 68]
    print("clean never-smokers aged 30-68:", len(clean))
    print("osa:", sum("osa" in p["flags"] for p in P.values()), "htn:", sum("hypertension" in p["flags"] for p in P.values()),
          "t2d:", sum("type2_diabetes" in p["flags"] for p in P.values()), "scol:", sum("scoliosis" in p["flags"] for p in P.values()))
    print("bmi>=35:", sorted(round(bmi_of(p),1) for p in P.values() if bmi_of(p) and bmi_of(p) >= 35))
