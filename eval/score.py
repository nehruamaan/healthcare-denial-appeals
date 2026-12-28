"""Score run_state.jsonl against frozen gold. Scripted metrics only (judge metrics live elsewhere).

Agent results map to gold by criterion_id. Baseline picks its own labels, so each gold criterion is
matched to the baseline item with the most similar requirement text (local embeddings, sim >= MIN_SIM);
a gold criterion with no match counts as not_enough_information. Mapping is reported for manual spot-check."""
from __future__ import annotations
import json, sys, collections
import numpy as np
from appeals.config import FROZEN, RESULTS
from appeals.retrieval import store

MIN_SIM = 0.55
SCORED_SEPARATELY = {"SL-06"}


def load(set_name=None):
    rows = [json.loads(l) for l in (RESULTS / "run_state.jsonl").read_text().splitlines() if l.strip()]
    last = {r["job"]: r for r in rows}      # later records (retries) replace earlier ones
    if set_name == "v2":     # main run, with the changed cases replaced by their v2 reruns
        new = [r for r in last.values() if r["set"] == "v2"]
        changed = {(r["case"], r["arm"]) for r in new}
        return [r for r in last.values() if r["set"] == "main" and (r["case"], r["arm"]) not in changed] + new
    return [r for r in last.values() if set_name in (None, r["set"])]


def map_baseline(gold_crit: dict, out_items: list[dict], excerpts: dict[str, str]):
    if not out_items: return {}
    g_ids = list(gold_crit)
    g = store.embed([excerpts[i] for i in g_ids])
    b = store.embed([f"{c['requirement']} {c['policy_quote']}" for c in out_items])
    sims = g @ b.T
    return {gid: (out_items[int(sims[i].argmax())], float(sims[i].max())) for i, gid in enumerate(g_ids)}


def score_row(r: dict, excerpts: dict) -> dict:
    gold = json.load(open(FROZEN / r["case_key"] / "gold.json"))
    res = r.get("result") or {}; out = res.get("output")
    base = {"job": r["job"], "set": r["set"], "case": r["case"], "arm": r["arm"], "rep": r["rep"], "status": r["status"],
            "gold_action": gold["expected_action"], "separate": r["case"] in SCORED_SEPARATELY}
    if not out: return {**base, "action": None}
    scored = gold["scored_criteria"]
    if r["arm"] == "agent":
        got = {c["criterion_id"]: c["status"] for c in out["criteria"]}
    else:
        m = map_baseline({k: gold["criteria"][k] for k in scored}, out["criteria"], excerpts)
        got = {k: (v[0]["status"] if v[1] >= MIN_SIM else "not_enough_information") for k, v in m.items()}
    correct = sum(got.get(k, "not_enough_information") == gold["criteria"][k] for k in scored)
    v = res.get("validation") or {}
    miss_gold = gold["expected_action"] == "documentation_missing"
    return {**base, "action": out["action"], "action_ok": out["action"] == gold["expected_action"],
            "crit_correct": correct, "crit_total": len(scored), "faithfulness": v.get("faithfulness"),
            "invented": sum(1 for _, t in v.get("issues", []) if t == "invented_criterion"),
            "bad_quotes": sum(1 for _, t in v.get("issues", []) if "not_verbatim" in t),
            "false_supported": out["action"] == "appeal_supported" and gold["expected_action"] != "appeal_supported",
            "false_not_supported": out["action"] == "appeal_not_supported" and gold["expected_action"] != "appeal_not_supported",
            "missing_doc_expected": miss_gold, "missing_doc_flagged": bool(out["missing_documents"]) or out["action"] == "documentation_missing",
            "prompt_tokens": res["usage"]["prompt_tokens"], "latency_s": res["usage"]["latency_s"]}


def main(set_name):
    rows = load(set_name)
    excerpts_by_case = {}
    scored = []
    for r in rows:
        gold = json.load(open(FROZEN / r["case_key"] / "gold.json"))
        con = store.connect()
        ex = {x["criterion_id"]: x["excerpt"] for x in con.execute("SELECT criterion_id,excerpt FROM criteria WHERE policy_key=?", (gold["policy_key"],))}
        scored.append(score_row(r, ex))
    (RESULTS / f"scores_{set_name}.json").write_text(json.dumps(scored, indent=1))
    for arm in ("baseline", "agent"):
        s = [x for x in scored if x["arm"] == arm and x.get("action") and not x["separate"]]
        if not s: continue
        ct = sum(x["crit_total"] for x in s)
        print(f"{arm:9s} n={len(s)} action_acc={np.mean([x['action_ok'] for x in s]):.2f} "
              f"crit_acc={sum(x['crit_correct'] for x in s)/ct:.2f} "
              f"faith={np.nanmean([x['faithfulness'] if x['faithfulness'] is not None else np.nan for x in s]):.2f} "
              f"false_supported={sum(x['false_supported'] for x in s)} false_not_supported={sum(x['false_not_supported'] for x in s)} "
              f"invented={sum(x['invented'] for x in s)} bad_quotes={sum(x['bad_quotes'] for x in s)} "
              f"med_tokens={int(np.median([x['prompt_tokens'] for x in s]))} med_lat={np.median([x['latency_s'] for x in s]):.0f}s")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
