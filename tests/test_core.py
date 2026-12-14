import json
from appeals import arms
from appeals.llm.gemini import MockClient
from appeals.retrieval import search, store
from appeals.validate import citations
from appeals.validate.logic import _combine, MET, NOT_MET, UNKNOWN
from appeals.config import FROZEN


def test_all_any_logic():
    assert _combine("ALL", [MET, MET]) == MET
    assert _combine("ALL", [MET, NOT_MET, UNKNOWN]) == NOT_MET
    assert _combine("ALL", [MET, UNKNOWN]) == UNKNOWN
    assert _combine("ANY", [NOT_MET, MET]) == MET
    assert _combine("ANY", [NOT_MET, UNKNOWN]) == UNKNOWN
    assert _combine("ANY", [NOT_MET, NOT_MET]) == NOT_MET


def test_policy_gate_never_falls_back():
    p = search.parse_request((FROZEN / "BA-02__aetna.cpb0157" / "letter.txt").read_text())
    assert search.policy_gate(p, ["aetna.cpb0157"]) == "aetna.cpb0157"
    assert search.policy_gate(p, ["cigna.cp0051"]) is None
    assert search.policy_gate(p, []) is None


def test_agent_cannot_decide_without_policy_and_makes_no_call():
    called = []
    c = MockClient(lambda s, u: called.append(1) or "{}")
    r = arms.run_agent(c, "BA-02__aetna.cpb0157", ["cigna.cp0051"])
    assert r["output"]["action"] == "cannot_decide" and not called


def test_validator_catches_fake_quote_number_and_invented():
    out = {"criteria": [
        {"criterion_id": "X1", "chart_id": "D01.p2", "chart_evidence": "22 events per hour", "policy_quote": "", "policy_page": 0},
        {"criterion_id": "X2", "chart_id": "D01.p2", "chart_evidence": "40 events per hour", "policy_quote": "", "policy_page": 0},
        {"criterion_id": "BOGUS", "chart_id": "Z99", "chart_evidence": "x", "policy_quote": "", "policy_page": 0}]}
    v = citations.validate(out, {"D01.p2": "Apnea-hypopnea index (AHI) 22 events per hour overall"}, None, allowed_ids={"X1", "X2"})
    kinds = {t for _, t in v["issues"]}
    assert {"chart_quote_not_verbatim", "invented_criterion", "chart_id_missing"} <= kinds
    assert not any(i[0] == "X1" for i in v["issues"])
    assert v["criteria_with_issues"] == 2


def test_parse_all_cases_resolve():
    for d in FROZEN.iterdir():
        if d.is_dir():
            m = json.load(open(d / "meta.json"))
            p = search.parse_request((d / "letter.txt").read_text())
            assert search.policy_gate(p, [m["policy_key"]]) == m["policy_key"] and p["pathway"] == m["pathway"]
