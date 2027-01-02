# Denial-appeal agent

A retrieval-based agent that reads an insurance denial, checks the patient chart against the payer's medical policy rule by rule, and drafts an appeal for a human to approve. It is evaluated against a plain Gemini call given the same chart and policy, to inform a build / buy / extend decision for a health system.

**Prototype on synthetic data.** No connection to hospital systems and no way to submit anything: every output is a draft pending approval.

## Highlights

- **Every rule is reported separately**, with chart evidence and the policy page, so a reviewer can check the draft line by line.
- **All of the agent's quotes passed a word-for-word check** against the chart and policy.
- **About a third of the prompt tokens** of the plain model call (median 4.6K against 12.8K).
- **Never guesses a policy.** If the cited policy is missing or wrong, it returns `cannot_decide` without calling the model.
- **Runs at zero cost** on the Gemini free tier with local embeddings.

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

Deterministic filters decide what is eligible; ranking only orders items within that set. Similarity search never decides which criteria apply. Everything lives in one SQLite file.

The baseline receives the full policy and full chart in one frozen prompt. Both use the same model (`gemini-3.8-flash`, temperature 0) and the same output schema.

## Results

30 cases across sleep apnea, bariatric surgery and lumbar fusion, covering 8 payer policies. One case with an ambiguous criterion is scored separately, so the figures cover 29.

**Version 1: first complete run**

| | Baseline | Agent |
|---|---|---|
| Right action | 28 of 29 | 26 of 29 |
| Citation faithfulness | 0.81 | 1.00 |
| Quotes failing the word-for-word check | 23 | 0 |

Neither arm wrongly supported or wrongly rejected an appeal. The agent's three misses were traced to their causes: one to a fact missing from the test chart, and two to the ALL / ANY code overriding a correct model answer on policies with several approval routes.

**Version 2: after correcting six test charts**

| | Baseline | Agent |
|---|---|---|
| Right action | 28 of 29 | 29 of 29 |
| Citation faithfulness | 0.80 | 1.00 |
| Quotes failing the word-for-word check | 26 | 0 |

Version 2 measures the effect of the data corrections. Because they were made after version 1 was seen, it is not an independent test.

### Reading these results

- **What they support:** the agent produces a rule-by-rule, verifiably quoted draft from a much smaller prompt.
- **What they do not show:** that it decides better than the plain model call.
- **Criterion accuracy is not used to compare the arms.** The agent is given the rule checklist, while the baseline often answers several rules in one line, which the scorer penalises. [`eval/matching_audit.py`](eval/matching_audit.py) quantifies this.
- **A failed quote is not necessarily invented.** Most of the baseline's failures were real source text that had been joined or trimmed.

Full records of every model call are in [`results/v1/`](results/v1/) and [`results/v2/`](results/v2/).

## Evaluation design

- **Cases:** Synthea base records extended with authored clinical notes. The facts each policy turns on appear only as free text, and answer tags are never shown to either arm.
- **Answer key:** computed from each policy's ALL / ANY logic and cross-checked against 70 expected rows, with no mismatches.
- **Controls:** frozen prompts, hashed inputs, a sequential resumable runner that logs every call, and a scripted scorer.

## Limitations

- The criteria and answer key have not had an independent reviewer.
- One run per case, so run-to-run variation is not yet measured.
- The synthetic charts have known inconsistencies: in 15 of 30, the age in the note differs from the patient record; some structured entries contradict the notes; 8 have entries dated after the request.
- Letter quality, review time and cost are not yet measured.

## Next steps

1. Independent review of the criteria and answer key.
2. Give the baseline the same checklist, so rule-level accuracy can be compared fairly.
3. Repeat runs and missing-policy cases.
4. Blind review, timed review and the cost model.

## Running it

Requires [uv](https://docs.astral.sh/uv/), Python 3.13 and a Gemini API key.

```bash
uv sync
cp .env.example .env                        # add GEMINI_API_KEY (git-ignored)
uv run python -m appeals.retrieval.store    # build data/corpus.db (about 10 minutes on CPU)
uv run pytest -q
uv run python -m appeals.runner --set main --dry    # list the calls; drop --dry to run them
PYTHONPATH=src uv run python eval/score.py main
```

- The runner stops cleanly at the daily quota; rerun the same command to continue.
- Three large baseline prompts (100K to 160K tokens) are skipped unless you pass `--include-heavy`.
- Use the frozen cases as committed. Rebuilding them with `appeals.cases.build` can change chart IDs.

## Repository layout

| Path | Contents |
|---|---|
| `src/appeals/` | Agent, baseline, retrieval, logic, citation check, runner |
| `data/criteria/` | Criteria for the 8 policies, each excerpt checked against its PDF page |
| `data/cases_frozen/` | Charts, letters and answer keys (current, version 2) |
| `eval/` | Scorer and matching analysis |
| `results/` | Frozen results |
| `finance/` | Cost model outline (inputs are placeholders) |
