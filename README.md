# Denial-appeal agent prototype

Tests whether a purpose-built, retrieval-based denial-appeal agent beats a baseline Gemini model that is given the same chart and the same policy. The results feed a build / buy / extend recommendation for a health system.

**Safety boundaries:** synthetic data only. No connection to hospital systems. There is no submit path. Every output is a draft for a human to approve.

**Zero cost by design:** Gemini free tier (sequential runs), local embeddings, local Ollama judge (not yet built).

## Status

**Short version:** the agent reports every policy rule separately and its quotes match the sources word for word, on about a third of the prompt tokens. The results do **not** show that it judges rules or picks the final action better than the baseline. See [Results](#results-preliminary).

| Piece | State |
|---|---|
| Policy ingest, criteria YAML (8 policies, 114 criteria), excerpt check | done; criteria are **drafts with no second reviewer** |
| Answer-key logic (ALL/ANY), cross-check against 70 expected rows | done, 0 mismatches |
| 30 test and 3 practice cases | done; dataset is now version 2 |
| Retrieval, both arms, citation check, resumable runner, scorer | done |
| Main run, version 1 (30 pairs, 60 calls) | done; frozen in `results/v1/`, git tag `results-v1` |
| Version 2 reruns (6 corrected cases, 12 calls) | 11 of 12; the baseline on LF-06 waits on the daily quota |
| Variability and missing-policy runs | not run |
| Local judge, blind side-by-side, timed review, paired tests | not built |
| Cost model prices and review minutes | not filled in |

## The two arms

Same model, same output schema (`src/appeals/schemas.py`), same chart IDs, temperature 0.

- **Baseline** (`arms.run_baseline`): one frozen prompt with the full policy text and the full chart text.
- **Custom agent** (`arms.run_agent`): custom hybrid retrieval, then one Gemini call. The overall result and the action are computed in code from the policy's ALL/ANY groups, not by the model.

### Retrieval architecture (not generic RAG)

Deterministic filters decide what is eligible. Ranking only orders items within the eligible set. Everything is in one SQLite file, `data/corpus.db`.

1. **Parse the request** with rules and alias tables (payer, policy, pathway, request date).
2. **Policy gate (SQL).** If the cited policy is missing or wrong the result is `cannot_decide`, with no model call. It never falls back to another payer.
3. **Criteria fetch (SQL, exact)** for the policy and pathway, with groups intact.
4. **Policy passages:** BM25 (FTS5) and dense (bge-small) search inside that one policy, fused with reciprocal rank fusion. An exact page match is used first.
5. **Chart evidence:** metadata filter on document type per criterion fact, then hybrid ranking for hints. Whole eligible documents go into the prompt (no top-k truncation).
6. **Citation validator** (`validate/citations.py`): quotes must appear verbatim, chart IDs must exist, and criteria outside the checklist are flagged as invented.

## Data

- `data/raw/`: the 8 payer policy PDFs, the case workbook, the source tracker, the evaluation plan, and a Synthea subset (the Synthea CSVs are git-ignored; see `RUN_INFO.txt`).
- `data/criteria/*.yaml`: atomic criteria per policy with groups and `not_required` lists. Every excerpt is checked verbatim against its PDF page (`uv run python -m appeals.ingest.criteria_loader`).
- `data/cases_src/facts.yaml`: canonical facts per case. Facts that policies turn on exist only as free text in authored note paragraphs; gold fact tags are never shown to either arm.
- `data/cases_frozen/<case>__<policy>/`: `chart.txt`, `chart_items.json`, `letter.txt`, `gold.json`, `meta.json`, plus `manifest.json` with hashes.
- Main run = 30 pairs (one payer per case, 15 meets / 15 does not meet, all 8 policies). The other 40 key rows are kept but not run.

## Setup and commands

```
uv sync
cp .env.example .env        # add GEMINI_API_KEY; the .env file is git-ignored
uv run python -m appeals.retrieval.store    # build data/corpus.db (about 10 minutes on CPU)
uv run pytest -q
uv run python -m appeals.runner --set practice|pilot|main|variability|missing [--limit N] [--dry]
PYTHONPATH=src uv run python eval/score.py main
PYTHONPATH=src:eval uv run python eval/matching_audit.py
```

Do not rebuild the frozen cases with `appeals.cases.build`: it can reorder records with the same date and change their chart IDs.

Python 3.13 is required here. On this machine 3.11 failed the TLS handshake to the Gemini API.

Heavy baseline calls are deferred by default: the baseline arm on Aetna CPB 0157 (about 160K tokens), Aetna CPB 0743 (about 120K) and Cigna CP 0051 (about 100K) uses most of the free daily quota. They are skipped unless you pass `--include-heavy`, which runs them last. Agent calls on those policies (about 5K tokens) still run. Until the deferred calls are done, baseline results on those 3 policies are missing and any comparison must say so.

The runner is sequential and resumable. Each call is appended to `eval/results/run_state.jsonl`. On a daily-quota error it stops cleanly; rerun the same command to continue.

## Metrics

Scripted: criterion accuracy, action accuracy (false supported and false not supported counted separately), citation faithfulness, invented criteria, missing-document and missing-policy detection, tokens, API latency.

Known limitation: the baseline names its own criteria, so they are matched to gold criteria by embedding similarity (threshold 0.55). This penalises a baseline answer that groups several rules (see Results).

Planned but not built: local Ollama judge for letter quality and unsupported claims (calibrated on 10 human-scored letters), blind side-by-side, timed human review, paired tests.

## Results (preliminary)

29 cases (SL-06 is scored separately). One run per case, synthetic data, answer key not independently reviewed.

| | Baseline v1 | Agent v1 | Baseline v2 | Agent v2 |
|---|---|---|---|---|
| Right action | 28 of 29 | 26 of 29 | 28 of 29 | 29 of 29 |
| Criterion accuracy (**not comparable, see below**) | 75% | 95% | 75% | 99% |
| Citation faithfulness (word-for-word check) | 0.81 | 1.00 | 0.80 | 1.00 |
| Quotes failing the check | 23 | 0 | 26 | 0 |

Median prompt tokens in version 1: baseline 12.8K, agent 4.6K.

**Version 2 is not an independent test.** Six charts were missing facts that the answer key relied on. They were corrected after the version 1 results had been seen. One rerun is outstanding, so the version 1 baseline answer for LF-06 is scored against the new key.

**The criterion accuracy gap mostly comes from scoring.** The agent is given the rule checklist. The baseline writes its own, often putting several rules in one line, and that one status is then graded against each rule it matches.

| Version 1 criteria (286) | Count | Baseline correct | Agent correct |
|---|---|---|---|
| Baseline line shared by several criteria | 221 | 151 (68%) | 208 (94%) |
| Baseline line used for one criterion only | 65 | 63 (97%) | 63 (97%) |

The 65 one-to-one criteria were picked out after the run and are probably the easier ones. They do not prove the arms are equal; they show this scorer cannot tell.

**A failed quote check does not mean invented text.** In version 1, all 10 failed chart quotes were real chart sentences that had been joined or trimmed. Of the 13 failed policy quotes, 11 used only words found on the cited page and 2 differed in wording.

## Open items

- Finish the last version 2 call.
- Give the baseline the same checklist so criterion accuracy can be compared fairly (a new prompt version).
- Run the missing-policy and variability sets.
- Second-pass review of the criteria and the answer key.
- Known data defects not yet fixed: in 15 of 30 test charts the age in the clinical note differs from the patient record; some Synthea records contradict the notes; 8 charts have records dated after the request date.
- Build the local judge, blind review and timed review; fill in the cost model. The values in `finance/cost_model.py` are placeholders, not findings.
- Refine the coarse clause splitting for Independent Health.
- Out of scope: the vendor comparison and the decision memo.
