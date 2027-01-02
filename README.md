# Denial-appeal agent

A retrieval-based agent that reads an insurance denial, checks the patient chart against the payer's medical policy rule by rule, and drafts an appeal for a clinician to approve. It is evaluated against a general-purpose model call given the same chart and policy, to inform a build / buy / extend decision for a health system.

## What has been built

- **Custom hybrid retrieval:** deterministic policy and criteria filters, then keyword and semantic search within the eligible set.
- **Rule-by-rule drafts:** every policy criterion is reported with its status, chart evidence and policy page.
- **Verification in code:** a citation check on every quote and ALL / ANY policy logic applied outside the model.
- **Safe by design:** a missing or wrong policy returns `cannot_decide` without a model call, and nothing can be submitted.
- **Evaluation system:** 30 appeal cases across 8 payer policies, an answer key derived from policy logic, frozen prompts, a resumable runner and a scripted scorer.

## How it works

```mermaid
flowchart LR
    A[Denial letter] --> B[Parse payer, policy,<br>pathway, date]
    B --> C{Policy<br>on file?}
    C -- no --> X[cannot_decide]
    C -- yes --> D[Fetch all criteria<br>exact SQL]
    D --> E[Policy passages<br>BM25 + dense]
    D --> F[Chart evidence<br>filtered, then ranked]
    E --> G[One model call]
    F --> G
    G --> H[ALL / ANY logic<br>in code]
    H --> I[Citation check]
    I --> J[Draft pending<br>human approval]
```

Similarity search never decides which criteria apply: the full set for the cited policy is fetched exactly. Everything lives in one SQLite file, and both arms use the same model (`gemini-3.8-flash`, temperature 0) and output schema.

## First evaluation

Sleep apnea, bariatric surgery and lumbar fusion. 29 cases scored, with one ambiguous case reported separately.

| | General model call | Agent |
|---|---|---|
| Citation faithfulness (word-for-word) | 0.81 | **1.00** |
| Quotes failing the check | 23 | **0** |
| Median prompt tokens | 12.8K | **4.6K** |
| Right final action | 28 of 29 | 26 of 29 |
| Appeals wrongly supported or rejected | 0 | 0 |

The agent produced fully verifiable, criterion-level drafts from about a third of the context. Final-action accuracy is the next target: its misses were traced to a gap in one test chart and to how the code combines policies with several approval routes. Full records of every model call are in [`results/v1/`](results/v1/).

*Evaluated on synthetic patient data; clinical review of the answer key is the next validation step.*

## Next steps

1. Compare against a baseline given the same criteria checklist, to isolate the contribution of retrieval.
2. Independent clinical review of the criteria and answer key.
3. Timed, blind review of drafts to measure reviewer effort.
4. Cost and return model for a health-system rollout.
5. Repeat runs and missing-policy testing.

## Running it

Requires [uv](https://docs.astral.sh/uv/), Python 3.13 and a Gemini API key.

```bash
uv sync
cp .env.example .env                        # add GEMINI_API_KEY
uv run python -m appeals.retrieval.store    # build the search database
uv run pytest -q
uv run python -m appeals.runner --set main --dry    # list the calls; drop --dry to run them
PYTHONPATH=src uv run python eval/score.py main
```

## Repository layout

| Path | Contents |
|---|---|
| `src/appeals/` | Agent, baseline, retrieval, policy logic, citation check, runner |
| `data/criteria/` | Criteria for the 8 policies, each excerpt checked against its source page |
| `data/cases_frozen/` | Charts, denial letters and answer keys |
| `eval/` | Scorer and analysis |
| `results/` | Frozen results |
