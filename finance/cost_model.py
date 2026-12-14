"""Cost model. Measured: tokens/latency from run_state.jsonl. Everything else is a LABELLED ASSUMPTION
(edit ASSUMPTIONS; nothing here is a quote or a vendor price). Token prices must be filled from the
provider's published list on the run date."""
from __future__ import annotations
import json, itertools, sys
from pathlib import Path
import numpy as np

ASSUMPTIONS = {
    "price_in_per_mtok": None,        # FILL: published $/1M input tokens on run date
    "price_out_per_mtok": None,       # FILL: published $/1M output tokens
    "loaded_hourly_rate": 60.0,       # ASSUMPTION: appeals analyst/nurse loaded $/h
    "manual_min_per_appeal": 45.0,    # ASSUMPTION: current manual minutes (tracker benchmark: $57.23/denial all-in)
    "review_min_baseline": None,      # MEASURE: human review minutes, baseline drafts
    "review_min_agent": None,         # MEASURE: human review minutes, agent drafts
    "appeals_per_year": 5000,         # ASSUMPTION
    "adoption": 0.6,                  # ASSUMPTION: share of appeals routed through the tool
    "infra_per_year": 24000.0,        # ASSUMPTION: Postgres/pgvector, hosting, monitoring
    "build_once": 150000.0,           # ASSUMPTION: implementation
    "maintain_per_year": 40000.0,     # ASSUMPTION: policy refresh + eval upkeep
    "error_rework_min": 20.0,         # ASSUMPTION: extra minutes when a draft needs rework
}


def measured_tokens(state: Path):
    out = {"baseline": [], "agent": []}
    for l in state.read_text().splitlines():
        r = json.loads(l)
        u = (r.get("result") or {}).get("usage")
        if u and r["status"] == "ok" and r["set"] in ("main", "pilot"):
            out[r["arm"]].append((u["prompt_tokens"], u["output_tokens"] + u["thinking_tokens"]))
    return {k: (np.mean([a for a, _ in v]), np.mean([b for _, b in v])) for k, v in out.items() if v}


def annual(arm: str, A: dict, tok: dict, error_rate: float, review_min: float) -> dict:
    n = A["appeals_per_year"] * A["adoption"]
    llm = 0.0
    if A["price_in_per_mtok"] is not None:
        tin, tout = tok[arm]
        llm = n * (tin * A["price_in_per_mtok"] + tout * A["price_out_per_mtok"]) / 1e6
    labor = n * (review_min + error_rate * A["error_rework_min"]) / 60 * A["loaded_hourly_rate"]
    fixed = A["infra_per_year"] + A["maintain_per_year"] if arm == "agent" else 0.0
    manual_cost = n * A["manual_min_per_appeal"] / 60 * A["loaded_hourly_rate"]
    return {"llm": llm, "labor": labor, "fixed": fixed, "total": llm + labor + fixed, "manual_equiv": manual_cost}


def sensitivity(A, tok, base_err):
    rows = []
    for vol, adopt, rmin, err in itertools.product([2000, 5000, 10000], [0.3, 0.6, 0.9], [10, 20, 30], [0.1, 0.25, 0.4]):
        a = {**A, "appeals_per_year": vol, "adoption": adopt}
        rows.append({"volume": vol, "adoption": adopt, "review_min": rmin, "error_rate": err,
                     "agent_total": annual("agent", a, tok, err, rmin)["total"],
                     "manual": annual("agent", a, tok, err, rmin)["manual_equiv"]})
    return rows


if __name__ == "__main__":
    tok = measured_tokens(Path(__file__).resolve().parents[1] / "eval/results/run_state.jsonl")
    print("measured mean (prompt, output+thinking) tokens per call:", {k: tuple(int(x) for x in v) for k, v in tok.items()})
    print("Fill price_* and review_min_* in ASSUMPTIONS before reading any dollar figure.")
