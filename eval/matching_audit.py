"""How much of the baseline's criterion score depends on the matching step (version 1 answers and key).

The baseline names its own criteria, so score.py maps each gold criterion to the most similar baseline item.
This splits the gold criteria by whether that item was used once or shared by several of them.
Run: PYTHONPATH=src:eval uv run python eval/matching_audit.py"""
import collections, json, subprocess
import score
from appeals.config import ROOT
from appeals.retrieval import store


def main():
    last = {}
    for line in (ROOT / "results/v1/run_state.jsonl").read_text().splitlines():
        r = json.loads(line); last[r["job"]] = r
    con = store.connect(); c = collections.Counter()
    for r in last.values():
        if r["set"] != "main" or r["arm"] != "baseline" or r["case"] in score.SCORED_SEPARATELY:
            continue
        gold = json.loads(subprocess.check_output(
            ["git", "show", f"results-v1:data/cases_frozen/{r['case_key']}/gold.json"], cwd=ROOT))
        excerpts = {x[0]: x[1] for x in con.execute(
            "SELECT criterion_id,excerpt FROM criteria WHERE policy_key=?", (gold["policy_key"],))}
        items = r["result"]["output"]["criteria"]
        mapping = score.map_baseline({k: gold["criteria"][k] for k in gold["scored_criteria"]}, items, excerpts)
        uses = collections.Counter(id(v[0]) for v in mapping.values() if v[1] >= score.MIN_SIM)
        agent = last[r["job"].replace("|baseline|", "|agent|")]
        got_agent = {x["criterion_id"]: x["status"] for x in agent["result"]["output"]["criteria"]}
        c["baseline_lines"] += len(items)
        for k, (item, sim) in mapping.items():
            unmatched = sim < score.MIN_SIM
            kind = "none" if unmatched else ("shared" if uses[id(item)] > 1 else "single")
            status = "not_enough_information" if unmatched else item["status"]
            c["gold_criteria"] += 1
            c[kind] += 1
            c[kind + "_baseline_correct"] += status == gold["criteria"][k]
            c[kind + "_agent_correct"] += got_agent.get(k, "not_enough_information") == gold["criteria"][k]
    print(dict(c))


if __name__ == "__main__":
    main()
