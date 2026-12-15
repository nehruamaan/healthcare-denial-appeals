# Denial-appeal agent prototype

Tests whether a purpose-built, retrieval-based denial-appeal agent beats a baseline Gemini model that is given the same chart and the same policy. The results feed a build / buy / extend recommendation for a health system.

**Safety boundaries:** synthetic data only. No connection to hospital systems. There is no submit path. Every output is a draft for a human to approve.

**Zero cost by design:** Gemini free tier (sequential runs), local embeddings, local Ollama judge (not yet built).

## Status

| Piece | State |
|---|---|
| Policy ingest, criteria YAML (8 policies, 114 criteria), excerpt verification | done; criteria are **drafts needing a human second pass** |
| Gold engine (ALL/ANY logic), answer-key cross-check (70 rows, 0 mismatches) | done |
| 30 test + 3 practice frozen cases, 5 missing-policy variants | done |
| Retrieval store and search (SQLite, FTS5, local embeddings) | done |
| Baseline arm, agent arm, citation validator, Gemini client, resumable runner | done |
| Scripted scoring (`eval/score.py`), cost-model skeleton, 5 tests | done |
| Pilot (10 pairs, 20 calls) | **12 of 20 calls done**; stopped by the free daily quota |
| Prompt freeze, main 30-pair run, variability run, missing-policy run | not started |
| Ollama judge, blind side-by-side packets, timed review, paired tests | not built |
| Cost model prices and measured review minutes | not filled in |
| Independent Health clause splitting (15 clauses, too coarse) | to refine |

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
uv run python -m appeals.cases.build        # rebuild frozen cases
uv run python -m appeals.retrieval.store    # build data/corpus.db (about 10 minutes on CPU)
uv run pytest -q
uv run python -m appeals.runner --set practice|pilot|main|variability|missing [--limit N] [--dry]
PYTHONPATH=src uv run python eval/score.py pilot
```

Python 3.13 is required here. On this machine 3.11 failed the TLS handshake to the Gemini API.

Heavy baseline calls are deferred by default: the baseline arm on Aetna CPB 0157 (about 160K tokens), Aetna CPB 0743 (about 120K) and Cigna CP 0051 (about 100K) uses most of the free daily quota. They are skipped unless you pass `--include-heavy`, which runs them last. Agent calls on those policies (about 5K tokens) still run. Until the deferred calls are done, baseline results on those 3 policies are missing and any comparison must say so.

The runner is sequential and resumable. Each call is appended to `eval/results/run_state.jsonl`. On a daily-quota error it stops cleanly; rerun the same command to continue.

## Metrics

Scripted: criterion accuracy, action accuracy (false supported and false not supported counted separately), citation faithfulness, invented criteria, missing-document and missing-policy detection, tokens, API latency.

Known limitation: the baseline names its own criteria, so they are matched to gold criteria by embedding similarity (threshold 0.55). Mappings need a manual spot check.

Planned but not built: local Ollama judge for letter quality and unsupported claims (calibrated on 10 human-scored letters), blind side-by-side, timed human review, paired tests.

## Pilot observations (6 pairs, not conclusions)

| | Baseline | Agent |
|---|---|---|
| Action accuracy | 0.83 | 1.00 |
| Criterion accuracy | 0.68 | 0.88 |
| Citation faithfulness | 0.69 | 1.00 |
| Median prompt tokens | 19.8K | 4.3K |

Six pairs is far too few to generalise. With 30 pairs, case-level differences under about 15 points cannot be told from chance.

## Open items

- **Free-tier quota:** the daily cap stopped the pilot. Large baseline prompts (Aetna CPB 0157 about 160K tokens) may stretch the main run over several days. Check which cap was hit in Google AI Studio.
- **Second-pass review** of criteria and the answer key by a named second reviewer.
- **Key discrepancies to resolve:** Emblem repeat-fusion documents, Univera "e.g." threshold, Independent Health state-product branch, MetroPlus "greater than 35".
- **Ollama** needs to be installed for the judge.
- **Cost model:** fill published token prices and measured review minutes. The hourly rate, volumes and fixed costs in `finance/cost_model.py` are labelled placeholders, not findings.
- Out of scope here: the vendor comparison and the decision memo.
