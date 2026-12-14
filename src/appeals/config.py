"""Project paths and the frozen policy registry."""
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA = ROOT / "data"
RAW = DATA / "raw"
CORPUS = DATA / "corpus"
DB_PATH = DATA / "corpus.db"
FROZEN = DATA / "cases_frozen"
RESULTS = ROOT / "eval" / "results"


@dataclass(frozen=True)
class Policy:
    policy_key: str       # stable ID used everywhere (payer.policy)
    payer: str            # canonical payer
    policy_id: str        # payer's own number
    topic: str            # sleep_apnea | bariatric | lumbar_fusion
    pathways: tuple[str, ...]
    lob: str              # line-of-business / population note
    applies_ny: bool
    file: str
    tracker_row: int


POLICIES: dict[str, Policy] = {p.policy_key: p for p in [
    Policy("univera.1.01.06", "Univera", "1.01.06", "sleep_apnea",
           ("cpap_initial", "cpap_continuation"), "commercial", True, "univera_1.01.06.pdf", 14),
    Policy("cigna.cp0158", "Cigna", "CP 0158", "sleep_apnea",
           ("hgns",), "commercial", True, "cigna_cp0158.pdf", 22),
    Policy("cigna.cp0051", "Cigna", "CP 0051", "bariatric",
           ("bariatric_initial",), "commercial", True, "cigna_cp0051.pdf", 21),
    Policy("aetna.cpb0157", "Aetna", "CPB 0157", "bariatric",
           ("bariatric_initial",), "commercial", True, "aetna_cpb0157.pdf", 19),
    Policy("metroplus.um_mp202", "MetroPlus", "UM-MP202", "bariatric",
           ("bariatric_initial",), "medicaid_essential", True, "metroplus_um_mp202.pdf", 7),
    Policy("independenthealth.m20140724001", "Independent Health", "M20140724001", "bariatric",
           ("bariatric_initial",), "commercial_and_state", True, "independent_health_m20140724001.pdf", 18),
    Policy("emblem.mg_mm_su_55cc2", "EmblemHealth", "MG.MM.SU.55cC2", "lumbar_fusion",
           ("lumbar_fusion", "lumbar_fusion_repeat"), "commercial", True, "emblem_mg_mm_su_55cc2.pdf", 15),
    Policy("aetna.cpb0743", "Aetna", "CPB 0743", "lumbar_fusion",
           ("lumbar_fusion", "lumbar_fusion_repeat"), "commercial", True, "aetna_cpb0743.pdf", 16),
]}

PAYER_ALIASES = {
    "univera": "Univera", "univera healthcare": "Univera",
    "cigna": "Cigna", "cigna healthcare": "Cigna",
    "aetna": "Aetna",
    "metroplus": "MetroPlus", "metroplushealth": "MetroPlus", "metroplus health plan": "MetroPlus",
    "independent health": "Independent Health",
    "emblemhealth": "EmblemHealth", "emblem health": "EmblemHealth", "emblem": "EmblemHealth",
}

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
