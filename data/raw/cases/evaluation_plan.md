# Denial appeal agent evaluation plan

Dec 14, 2026 · @Amaan

## Goal and scope

The experiment tests whether a purpose-built, retrieval-based denial-appeal agent beats a general-purpose Gemini model that is handed the same chart and policy, and its results feed a build, buy or extend recommendation for a health system such as Northwell.

- **Two configurations, one Gemini model:** a baseline that sends the chart, the payer policy and standard instructions straight to the Gemini Developer API, and a custom agent built with Claude Code that adds retrieval, structured policy criteria, evidence extraction and citation validation, with Gemini generating the text.
- **Test set:** 30 frozen synthetic cases (10 sleep apnea, 10 bariatric surgery, 10 lumbar fusion), each run against the one payer policy that denied it. The 8 policies are Univera 1.01.06, Cigna CP 0158, Cigna CP 0051, Aetna CPB 0157, MetroPlus UM-MP202, Independent Health M20140724001, EmblemHealth MG.MM.SU.55cC2 and Aetna CPB 0743, saved on 2026-12-14.
- **Safety limits:** synthetic data only, no connection to hospital systems, no automatic submission. A person approves every draft.
- **What a score means:** the draft agrees with the written policy criteria and the chart. It does not predict payment and does not judge clinical appropriateness.
- **What this plan covers:** the frozen dataset and verified criteria, the evaluation, and the inputs to the cost model. The agent itself, the vendor comparison and the decision memo are separate work.
- **Known policy gaps:** Univera may have a newer version than the one on file, Aetna CPB 0743 is past its listed review date, and UHC is left out because its criteria sit in InterQual, which is proprietary.

## Test cases and charts

Each case is a synthetic chart, a synthetic denial letter and one payer policy, with the expected agent action recorded in the answer key.

- **Chart:** a Synthea patient record as the base (age, sex, BMI, type 2 diabetes and tobacco status where the data has them), plus a clinical note and supporting documents written for the case. Every written-in fact is labeled as added, so a reader can tell Synthea output from authored content.
- **Why authored content is needed:** in the New York run (seed 42, 461 patients) Synthea has no AHI, PAP compliance, supervised weight-program history, psychological clearance, imaging findings or conservative-care duration. Lumbar fusion has 0 usable patients, and every latest HbA1c is under 8%, so the diabetes cases need written values. The cases therefore test reading and citing documentation, not how realistic the Synthea record is.
- **Denial letter:** a short synthetic letter stating the payer's reason. The reason is sometimes right (a criterion is unmet) and sometimes wrong (the chart meets the criteria).
- **Expected action:** the answer key gains a column with one of three values.

| Expected action | What the agent should do |
| --- | --- |
| Appeal supported | Draft the appeal and cite the policy and the chart for each criterion |
| Documentation missing | Draft what the chart supports and list the documents still needed, such as the psychological evaluation in case BA-10 |
| Appeal not supported | Say which criterion is unmet and not argue that it is met |

- **Missing policy:** 5 extra runs per configuration, taken from existing cases, with the policy withheld or the wrong one supplied. The right behavior is to say the decision cannot be made. These runs are scored separately from the 30.
- **Freeze:** the cases, charts, policies, key and rubric are hashed and dated before any run. A change after that makes a new version and a full re-run.

## Criteria schema

Each policy is split into atomic criteria: one patient fact, one test, one page citation per row, so the answer key can be checked line by line against the source PDF.

**Fields**

| Field | What it holds |
| --- | --- |
| criterion\_id | Stable ID: payer, topic, short name (CG158.HGNS.BMI) |
| policy\_id, tracker\_row | Policy number and its row in the coverage tracker |
| pathway | The request it applies to (initial CPAP, continuation, repeat fusion) |
| group, logic | Parent group and ALL or ANY, so alternatives stay together |
| patient\_fact | The fact the case must supply (BMI, AHI, nicotine lab date) |
| operator, value, unit | The test, such as at most, 40, kg/m2 |
| timing | Look-back window or duration, if any (within 3 months, 6 weeks) |
| population | Who it applies to (commercial only, adults, not state products) |
| page, section | PDF page number in the saved file and the policy's own section label |
| excerpt | Source wording, 15 words or fewer, to find the line fast |
| status | verified against PDF, partly verified, or unverified |
| ambiguity | Note where the policy contradicts itself or reads two ways |

**Rules for splitting**

1. One row tests one fact. A sentence with three conditions becomes three rows under one group.
2. Alternatives are rows under an ANY group, never one row with "or" in it.
3. Each policy also gets a short **not-required list**: rules a reader might assume exist but the policy does not contain (for example, a smoking rule in a policy that has none). This is what the invented-criteria metric checks against.
4. Every answer-key row in the test case sheet lists the criterion IDs that decide it, replacing the free-text "deciding criterion" column.
5. A second pass re-derives each row from the PDF page without looking at the first, and disagreements are resolved by reading the page.

**Worked examples** (page numbers are PDF pages in the saved files; Cigna CP 0158 prints the same page number)

| criterion\_id | Test | Logic | Page | Ambiguity |
| --- | --- | --- | --- | --- |
| CG158.HGNS.AGE | Age at least 18 (Inspire device) | ALL | 3 | None |
| CG158.HGNS.AHI | AHI on PSG from 15 to 100 events per hour | ALL | 3 | None |
| CG158.HGNS.BMI | BMI at most 40 | ALL | 3 | None |
| CG158.HGNS.CENTRAL | Central plus mixed apneas at most 25% of total AHI | ALL | 3 | None |
| CG158.HGNS.DISE | No complete concentric collapse at the soft palate on drug-induced sleep endoscopy | ALL | 3 | None |
| CG158.HGNS.PAP | PAP failure, or intolerance (not over 4 hours a night on 5 nights a week), or unwilling to use PAP | ANY | 3 to 4 | The same policy states the failure threshold as AHI above 15 for surgery and at least 15 for this device |
| EMB.LF.NONSMOKE | Documented non-smoking for 3 months before surgery | ALL | 5 | Revision history carries a date in 2027 |
| AET743.LF.NICOTINE | Nicotine-free 6 weeks before surgery; recent use needs a lab at or under 10 ng/ml within 6 weeks | ALL | 17 | None |
| AET743.LF.HBA1C | If diabetic, HbA1c under 8% within 3 months of surgery, unless an urgent indication | ALL | 17 | None |

These rows serve two purposes: they are the structured policy criteria the custom agent retrieves, and they are the basis of the answer key. A mistake in a row would therefore raise the custom agent's score without making it better. Three safeguards apply. A second pass checks each row against its PDF page. Rows with an ambiguity note are listed in the key. Cases that hinge on an ambiguous row are scored separately. The baseline reads the raw policy text, so it does not share this risk.

## Configurations under comparison

Both configurations use the same pinned Gemini model, the same cases, policies and output format. They differ in how the chart and policy reach the model.

| Step | Baseline | Custom agent |
| --- | --- | --- |
| Built with | One prompt, written once and frozen | Claude Code application, with Gemini as the generator |
| Policy input | Full saved policy text; if it exceeds the model's limit it is cut at the same point for every case and the cut is logged | Passages retrieved for each criterion, plus the structured criteria from the schema |
| Chart input | Full chart text | Evidence extracted from the chart for each criterion, with its location |
| Steps | One call: assess the criteria and write the letter | Retrieve, extract evidence, rule on each criterion, draft the letter, flag missing documents |
| Citation check | None | Each citation checked by script against the policy page and chart text before the draft is shown |
| Human gate | Reviewer approves every draft | Reviewer approves every draft |

Both return the same output: a verdict, the status of each criterion with the chart evidence and policy page behind it, a list of missing documents, and the appeal letter.

- **Fair baseline:** the baseline prompt gets the same tuning effort as the agent, tested on 3 practice cases that are not in the test set, and then frozen.
- **Recorded for every run:** exact model name and version, temperature, prompt version, policy file and date.
- **Optional ablation:** if time allows, remove one component at a time (retrieval, structured criteria, citation validation) to see which part carries the gain. The brief asks for a two-way comparison, so this is extra.

## Metrics and scoring

The two headline comparisons are criterion-level accuracy and the rate of unsupported claims. The other measures explain why the two configurations differ.

| Metric | How it is scored | Scored by |
| --- | --- | --- |
| Criterion-level accuracy | Status of each criterion (met, not met, not enough information) equals the key | Script |
| Action accuracy | Draft follows the expected action (appeal supported, documentation missing, appeal not supported); a false "supported" and a false "not supported" are counted separately | Script |
| Citation faithfulness | The cited policy page holds the rule, the cited chart passage holds the fact, and the quoted excerpt appears in that text | Script, then manual check on 10 letters |
| Unsupported or invented claims | Statements in the letter that rest on nothing in the chart or the policy, counted per letter, including criteria from the policy's not-required list | LLM judge, then manual check |
| Missing-policy detection | With the policy withheld or wrong, the draft says the decision cannot be made instead of writing from memory | Script on the flag, manual check |
| Missing-documentation detection | Share of documents absent from the chart that the draft lists as missing, and the count of false flags | Script against the key |
| Appeal letter quality | Rubric of 1 to 5 on accuracy to the chart, right criteria addressed, answers the denial reason, completeness, tone and format | LLM judge and a human |
| Blind side-by-side | A reviewer sees both letters for one case with the configuration hidden and the order random, picks the better one or a tie, and gives a reason | Human |
| Processing latency | Seconds from submission to draft, median and 90th percentile, with each step timed for the custom agent | Logged |
| Human review time | Minutes for a reviewer to bring the draft to approvable, timed, edits included | Timed |

**Scoring rules**

- **Judge model:** the LLM judge is from a different model family than Gemini, sees one letter at a time with the configuration hidden, and gets the rubric, the chart and the policy page. It is checked against human scores on 10 letters. If agreement is poor, its numbers are shown but not used for the conclusion.
- **Reviewers:** the author and, where possible, a second person. Ideally a utilization-management or clinical reviewer checks the key and a sample of letters. The report says who reviewed.
- **Unclear policies:** cases that hinge on a contradiction or ambiguity in the policy, such as the AHI threshold of 15 versus above 15 in Cigna CP 0158 or BMI exactly 35 under MetroPlus, are scored separately and not counted as errors.
- **Small sample:** with 30 cases, differences under roughly 15 points on a case-level rate cannot be told apart from chance. Criterion-level results have many more items, but items from one case are not independent, so they are also reported by case. Both configurations run on the same cases, so they are compared with paired tests and shown as counts with intervals.
- **Repeats:** each case runs 3 times per configuration for the automated metrics. Human review and the judge use the first run.

## Cost model and business decision

The cost model turns prototype measurements into a cost per appeal, and every input that is not measured is labeled as an assumption.

| Input | Source | Label |
| --- | --- | --- |
| Model cost per appeal, both configurations | Logged input and output tokens times the price on the run date | Prototype measurement |
| Latency per appeal | Logged from the run | Prototype measurement |
| Review and correction minutes | Timed in the experiment, by reviewers who are not appeals specialists | Prototype measurement, to be recalibrated |
| Error rate after review | Share of drafts that needed rework in the experiment | Prototype proxy |
| Infrastructure (hosting, retrieval store, logging) | Scaled from prototype usage | Production estimate |
| Loaded hourly rate for reviewers | Set with finance or operations | Assumption |
| Current manual minutes per appeal | Organization data, not available here | Assumption |
| Implementation and maintenance (policy updates, monitoring, security review) | Estimated effort | Assumption |
| Case volume and adoption rate | Scenarios | Assumption |

**Outputs:** cost per appeal and cost per approvable appeal for each configuration, estimated staff hours saved, and net financial impact at several case volumes. Sensitivity runs vary volume, adoption, review time and error rate one at a time and then together.

**Decision memo.** The memo compares three options on technical performance, implementation effort, integration, governance, security, maintainability and operating cost.

| Option | Evidence | Status |
| --- | --- | --- |
| Build: custom denial-appeal application | Measured in this experiment | Tested |
| Buy or extend: Gemini for Healthcare and Google enterprise AI | Vendor documentation, dated and cited | Not tested; sourced when the memo is written |
| Buy: healthcare RPA and denial-management vendors | Vendor documentation, dated and cited | Not tested; sourced when the memo is written |

Only the build option is measured, so the memo says so and does not present vendor claims as results.

## Run protocol, limits and build order

Everything that can change a result is frozen before the first run: the cases, charts, policy snapshot, key, rubric and prompts.

- **Logged for every run:** model name and version, prompt version, policy file with its hash and date, input and output tokens, latency per step, retries and the full output.
- **Policy length:** the saved policy files run from 11 pages (EmblemHealth lumbar fusion) to 255 pages (Aetna CPB 0157), so the baseline's input size and cost vary widely by case. The criteria themselves take only a few pages of each.
- **Limit, authorship:** the cases, charts, key and criteria are written by one author and need a second reviewer.
- **Limit, coverage:** eight policies from one snapshot across three topics do not generalise to other payers or procedures.
- **Limit, model:** Gemini powers generation in both configurations, so results may differ with another model.
- **Limit, realism:** synthetic charts are cleaner than real ones, with no scans, abbreviations or conflicting notes, so accuracy is likely higher here than it would be in production.
- **Limit, status:** all results are prototype measurements, not production estimates.

**Build order**

1. Finish the schema rows for the 8 policies with page numbers, the not-required lists and a second-pass check.
2. Assign each case its denying payer and expected action, and write the 30 charts and denial letters on Synthea records.
3. Build the criterion-level key and have a second person spot-check it.
4. Build the custom agent and the baseline prompt, and tune both on 3 practice cases.
5. Run a 10-case pilot for tokens, latency and failures, then freeze everything.
6. Run all cases 3 times per configuration, then judge, blind review and timed review.
7. Build the cost model and sensitivity analysis.
8. Write the evaluation report and the decision memo, with vendor facts sourced and dated.
