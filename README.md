# Denial-appeal agent

A retrieval-based agent that reads an insurance denial, checks the patient chart against the payer's medical policy rule by rule, and drafts an appeal for a clinician to approve. It is evaluated against a general-purpose model call given the same chart and policy, to inform a build / buy / extend decision for a health system.

## The idea

Most of the work in an appeal is matching: finding the payer's rule, finding the fact in the chart that answers it, and citing both. This project gives that work to AI and leaves the judgment with clinicians. The question it tests is **whether a hospital gains anything by building a purpose-built agent, compared with giving the same documents to a general model.**

## Why it matters

- **Denials are expensive to fight.** Hospitals spent an average of $57.23 per denied claim in 2023, up from $43.84 a year earlier, and about 70% of denials were eventually overturned ([Premier](https://premierinc.com/newsroom/blog/claims-adjudication-costs-providers-25-7-billion)).
- **Most denials are never challenged.** In Medicare Advantage, 11.5% of denied prior authorization requests were appealed in 2024, yet 80.7% of those appeals succeeded at least in part ([KFF](https://www.kff.org/medicare/medicare-advantage-insurers-made-nearly-53-million-prior-authorization-determinations-in-2024/)).
- **It takes dedicated staff.** Northwell Health's CEO describes about 400 employees whose sole job is fighting denials, with over 90% overturned ([Fortune](https://fortune.com/2026/11/10/google-gemini-for-healthcare-and-hospitals-northwell-medical-costs-affordability-insurance/)).

## What it aims to improve

| Today | With the agent |
|---|---|
| Staff search long policies for the rules that apply | The full rule set for the cited policy is retrieved exactly |
| Evidence is gathered from the chart by hand | Each rule is paired with a chart quote and its location |
| Gaps can surface after submission | Missing documents are flagged before the appeal is sent |
| Checking a draft means rereading the sources | Every quote is checked word for word and cited by page |

The goal is less preparation time per appeal, which makes more denials worth appealing. Timed review will measure it.

## How AI should be integrated, with people in control

| Step | Who does it |
|---|---|
| Find the policy, rules and chart evidence | AI |
| Check quotes and combine rules | Code, so the result can be audited |
| Flag missing documents or a missing policy | AI and code; staff resolve them |
| Judge medical necessity, edit and approve the letter | **Clinician** |
| Submit to the payer | **Staff, outside the tool** |

Every draft is marked pending approval, and the software has no submit function. In a hospital deployment, chart access should be read-only, and reviewer edits should be logged so that errors are found and corrected.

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

## Evaluation: two runs

### What was tested

Each case is a denial letter, a patient chart and the payer's policy. Both systems use the same model and must return a final action, a status for each policy rule, supporting quotes and a draft letter.

- **General model call:** gets the whole policy and the whole chart in one prompt.
- **Agent:** gets the exact rules, matching policy passages and filtered chart evidence; code then combines the rules and checks the quotes.

There are 30 synthetic cases covering sleep apnea, bariatric surgery and lumbar fusion. Results cover 29 of them. The other has an ambiguous policy rule and is scored separately; both systems chose the right action on it.

The right final action is one of three: support the appeal, do not support it, or ask for missing documents.

### Results at a glance

| | General model, v1 | Agent, v1 | General model, v2 | Agent, v2 |
|---|---|---|---|---|
| Right final action | 28 of 29 | 26 of 29 | 28 of 29 | **29 of 29** |
| Appeals wrongly supported or rejected | 0 | 0 | 0 | 0 |
| Quotes failing the word-for-word check | 23 | **0** | 26 | **0** |
| Median prompt tokens | 12.8K | **4.6K** | 12.8K | **4.6K** |

### Version 1: the first full run

All 30 cases were run through both systems (60 model calls). Every agent quote matched its source, using about a third of the prompt. The agent got three final actions wrong. In all three it asked for more documents when the chart should have been enough to decide:

| Case | Expected | Why the agent missed it |
|---|---|---|
| BA-09, bariatric | Support | The chart never said weight-loss drugs had been considered, although the answer key assumed it did. The agent was right to flag the gap. |
| LF-02, lumbar fusion | Do not support | The policy allows approval for scoliosis or for a slipped vertebra. The patient failed the first, and the chart said nothing about the second. The model answered correctly, but the code treated the silence as missing information. |
| LF-06, lumbar fusion | Do not support | The same problem in reverse: the chart did not mention scoliosis. |

### What was fixed after version 1

The misses pointed to incomplete test charts, so all 30 were checked against the answer key. Six were missing a fact the key relied on:

| Cases | Statement added to the chart |
|---|---|
| BA-04, BA-07, BA-09 | Weight-loss medication was considered |
| LF-01, LF-02 | No slipped vertebra on imaging |
| LF-06 | No scoliosis on imaging |

One rule in the LF-06 answer key changed from "not enough information" to "not met" to match its chart. No expected final action changed. **The prompts, the model and the agent's decision logic stayed the same.**

### Version 2: the six corrected cases, rerun

Both systems were rerun on the six corrected cases (12 model calls). The other 24 cases keep their version 1 results.

| Agent | Version 1 | Version 2 |
|---|---|---|
| Right final action | 26 of 29 | 29 of 29 |
| Policy rules judged correctly | 271 of 286 (95%) | 283 of 285 (99%) |

- **All three missed cases are now correct,** which confirms the cause found in version 1.
- **Twelve more rules are judged correctly.** Six of them are in BA-04 and do not relate to the sentence added there, so part of that gain may be normal variation between runs.
- **The general model stayed at 28 of 29.** It missed BA-04 both times by asking for more documents.

Rule accuracy is shown only for the agent. The general model writes its own list of rules, often several to a line, so its score is not comparable.

### What the two runs show

- **Consistent in both runs:** every agent quote can be verified, from about a third of the prompt.
- **Improved by complete charts:** final actions and rule-level accuracy. Version 2 reran cases whose problems were already known, so it confirms the diagnosis and is not a fresh test of accuracy.
- **Still to improve:** when a chart is silent on an alternative route to approval, the agent asks for documents instead of deciding. That is cautious, but it can create extra work for staff.

Full records of every model call: [version 1](results/v1/) and [version 2](results/v2/).

## Options for a hospital

Google launched [Gemini for healthcare](https://cloud.google.com/blog/products/ai-machine-learning/gemini-for-healthcare) in preview in November 2026, and it drafts appeals from the record and the plan's policy. The choice is therefore less about whether to use AI than about which parts a hospital should own.

| | Subscribe: Gemini for healthcare | Build: this agent on a pay-per-use model | Build: tuned local model |
|---|---|---|---|
| Model cost | No product price published; Gemini enterprise seats [start at $30 a month](https://cloud.google.com/gemini/pricing) | About $0.05 per appeal (measured tokens at [January 2027 rates](https://ai.google.dev/gemini-api/docs/pricing)) | About $44,000 a year for one always-on [cloud A100 GPU](https://cloud.google.com/products/compute/pricing/accelerator-optimized) |
| Example | 25 seats: from $9,000 a year | 5,000 appeals: about $240 a year | Same cost at any volume the GPU can handle |
| Other costs | Integration, training | Engineering, hosting, policy upkeep | All of those, plus tuning, validation and model operations |
| Strengths | Connects to health records, vendor support | Control over rules, checks and audit trail | Patient data can stay in the hospital's own environment; can learn from the hospital's own appeals |
| Check first | HIPAA terms while in preview | HIPAA agreement with the model provider | Accuracy against a hosted model |

**Where a local model fits.** On model fees alone, one GPU breaks even with pay-per-use at roughly 900,000 appeals a year, so cost is not the reason to run one. The case for it is data control, a model version that does not change unexpectedly, and tuning on past appeals and their outcomes. Open medical models such as [MedGemma 2](https://developers.google.com/health-ai-developer-foundations/medgemma) run on a single 80 GB GPU, though Google notes they need further adaptation and validation. Because retrieval and checking sit outside the model here, a local model can be swapped in and scored on the same cases.

## What this should tell hospitals

The working recommendation, which the next steps will test:

1. **Own the policy rules and the verification layer.** These hold the hospital's knowledge and make any model's output auditable.
2. **Treat the model as replaceable.** Subscribe, pay per use or run locally, depending on volume and data requirements.
3. **Judge tools on reviewer minutes and verifiable citations,** since staff time costs far more than model fees.
4. **Keep approval with clinicians,** and expand only as measured accuracy supports it.

## Next steps

1. Compare against a baseline given the same criteria checklist, to isolate the contribution of retrieval.
2. Independent clinical review of the criteria and answer key.
3. Timed, blind review of drafts to measure reviewer effort.
4. Full cost and return model, including staff time and integration.
5. Score an open medical model on the same cases, before and after tuning.
6. Repeat runs and missing-policy testing.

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
