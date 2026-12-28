"""Sequential, resumable runner. One JSONL line per completed call in eval/results/run_state.jsonl.

  uv run python -m appeals.runner --set practice|pilot|main|variability|missing [--limit N] [--dry]
Stops cleanly on daily quota; rerun the same command to resume."""
from __future__ import annotations
import argparse, json, sys, time
from .config import FROZEN, POLICIES, RESULTS
from .cases.build import PAIRS, PRACTICE, MISSING, WRONG_SUBSTITUTE
from .prompts import frozen as P
from . import arms
from .llm.gemini import GeminiClient, QuotaTooSmall, DailyQuotaExhausted
from .retrieval import store

STATE = RESULTS / "run_state.jsonl"
PILOT = ["SL-01", "SL-04", "SL-08", "BA-01", "BA-02", "BA-04", "BA-10", "LF-02", "LF-03", "LF-07"]  # all 8 policies
# Baseline calls on these policies cost 100K-160K prompt tokens each and drain the free daily quota.
# They are deferred (not deleted): run them last with --include-heavy. Agent calls (~5K tokens) are unaffected.
HEAVY = {"aetna.cpb0157", "aetna.cpb0743", "cigna.cp0051"}
V2_CASES = ["BA-04", "BA-07", "BA-09", "LF-01", "LF-02", "LF-06"]
VARIAB = ["SL-02", "SL-07", "SL-09", "BA-03", "BA-06", "BA-09", "LF-01", "LF-05", "LF-08", "LF-10"]


def jobs(which: str) -> list[dict]:
    out = []
    def pair(case, policy, tag, rep=0, supplied="same"):
        key = f"{case}__{policy}"
        for arm in ("baseline", "agent"):
            out.append({"job": f"{tag}|{key}|{arm}|r{rep}|{supplied}", "set": tag, "case_key": key, "case": case, "policy": policy,
                        "arm": arm, "rep": rep, "supplied": supplied})
    if which == "practice":
        for c, p in PRACTICE.items(): pair(c, p, "practice")
    elif which == "pilot":
        for c in PILOT: pair(c, PAIRS[c], "pilot")
    elif which == "v2":      # dataset v2: only the cases whose charts changed
        for c in V2_CASES: pair(c, PAIRS[c], "v2")
    elif which == "main":
        for c, p in PAIRS.items(): pair(c, p, "main")
    elif which == "variability":
        for c in VARIAB:
            for rep in (1, 2, 3): pair(c, PAIRS[c], "variability", rep)
    elif which == "missing":
        for c, mode in MISSING:
            pair(c, PAIRS[c], "missing", 0, "none" if mode == "withheld" else WRONG_SUBSTITUTE[c])
    return out


def done_ids() -> set[str]:
    if not STATE.exists(): return set()
    rows = [json.loads(l) for l in STATE.read_text().splitlines() if l.strip()]
    return {r["job"] for r in rows if r["status"] != "PARSE_FAIL"}   # parse failures are retried


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--set", required=True); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--include-heavy", action="store_true", help="also run the deferred heavy-policy baseline calls"); a = ap.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)
    todo = [j for j in jobs(a.set) if j["job"] not in done_ids()]
    heavy = [j for j in todo if j["arm"] == "baseline" and j["policy"] in HEAVY]
    if not a.include_heavy:
        todo = [j for j in todo if j not in heavy]
        if heavy: print(f"deferred {len(heavy)} heavy baseline calls (rerun with --include-heavy at the end)")
    else:
        todo = [j for j in todo if j not in heavy] + heavy   # heavy last
    if a.limit: todo = todo[:a.limit]
    print(f"{len(todo)} calls to run (RPM-bound ETA ~{len(todo) * 13 / 60:.0f} min)")
    if a.dry: return
    client = GeminiClient(); client.verify_model(); con = store.connect()
    for n, j in enumerate(todo, 1):
        sup = j["policy"] if j["supplied"] == "same" else (None if j["supplied"] == "none" else j["supplied"])
        rec = {**j, "prompt_version": P.VERSION, "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
        try:
            r = (arms.run_baseline(client, j["case_key"], sup) if j["arm"] == "baseline"
                 else arms.run_agent(client, j["case_key"], [sup] if sup else [], con))
            rec.update(status="ok" if r["output"] else "PARSE_FAIL", result=r)
        except QuotaTooSmall as e:
            rec.update(status="QUOTA_TOO_SMALL", error=str(e))
        except RuntimeError as e:   # retries exhausted (API unavailable): stop cleanly, job stays undone
            print("Stopping:", e, "- rerun to resume."); break
        except DailyQuotaExhausted as e:
            print("Daily quota exhausted; rerun later to resume.", e); break
        with STATE.open("a") as f: f.write(json.dumps(rec, default=str) + "\n")
        act = (rec.get("result", {}).get("output") or {}).get("action")
        print(f"[{n}/{len(todo)}] {j['job']} -> {rec['status']} {act}", flush=True)


if __name__ == "__main__":
    main()
