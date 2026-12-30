# Evaluation report

**Summary:** the primary run, GPT-5.4 Mini with the baseline prompt, scored 13/20 on held-out routing and missed 4 of 12 task emails. The one tested prompt change failed its predetermined rule and was not adopted. An exploratory comparison with GPT-6.3 Astra scored 18/20 and missed one task email, at a higher cost. The sample is too small to generalise from these results.

## Development and evaluation split

`src/split.py` divides the 40 labelled examples as evenly as complete groups allow, aiming for about 20 in each partition. It accepts label IDs only when choosing partitions, so reference answers cannot affect the result.

**Why groups matter:** near-identical emails in both partitions would let development examples reveal evaluation answers. Emails are grouped when they are:

- the same content, found by the duplicate detector
- the same conversation, support case or request, including reminders and translations
- successive notices from one supplier about the same property or programme, with similar text.

These links were reviewed by reading email content, and each has a recorded reason in `data/split_config.json`. Grouped emails are not necessarily duplicates: different invoices from one hotel are grouped but remain separate tasks. A shared subject, contact detail, signature, legal notice or generic template does not create a group.

**Assignment:** four reserved examples and their groups go to development. The remaining groups are shuffled with a fixed seed, then placed largest first in the smaller partition. The manifest records the IDs, groups, counts and seed, but no answers.

**Confirmed split:** generated with seed 42 and independently verified. It stayed fixed throughout the experiments.

| Item | Count |
| --- | ---: |
| Development examples | 20 |
| Held-out evaluation examples | 20 |
| Labelled groups | 33 |
| IDs in both partitions | 0 |
| Unlabelled emails, not scored | 110 |

## Metrics

| Metric | Why it is used |
| --- | --- |
| Routing accuracy | Shows overall agreement on the four dispositions |
| Exact task match | Requires the complete category set, because a missing category can leave work undone |
| Missed work | Measures the costliest error: a task that is not presented as work |
| Review referrals | Separates missed tasks that still reach a person from those that do not |
| Duplicate precision and recall | False duplicates hide work, while missed duplicates create repeated tasks |
| Human review precision and recall | Unnecessary reviews cost time, while missed reviews allow action on unclear information |

Every metric reports a count, denominator and percentage, or N/A when the denominator is zero. Missing, invalid and repeated predictions earn no credit and remain in label-based denominators. Precision counts usable predictions only. Scoring runs offline on saved predictions.

## Method: baseline and controlled improvement

This plan was agreed before the experiments:

1. Run the baseline and inspect errors on development examples only.
2. Choose one change based on those errors. Keep the model, inputs and duplicate detection the same unless one of them is the change being tested.
3. Freeze both versions before viewing any held-out result.
4. Score both on the same held-out IDs, with the same preceding arrivals available for duplicate detection.
5. Report the metrics alongside the number of emails that improved and worsened. Do not make further changes based on held-out results.

## Development baseline

One run on the 20 development examples, using `gpt-5.4-mini`, low reasoning effort and the `baseline` prompt. Routing accuracy was 17/20, with four errors in total because one email had the correct disposition but an extra category.

| Email | Expected | Predicted | Pattern |
| --- | --- | --- | --- |
| C016 | `human_review` | `no_action` | The latest message conflicts with the attachment |
| C024 | `human_review` | `tasks` | A clear request hides missing details needed to act |
| C026 | `tasks` | `no_action` | A forwarded invoice was not treated as work |
| C004 | `tasks` | `tasks` | `contracts` was added to a promotion change |

## Controlled experiment: uncertainty check

The hypothesis, expectations and decision rule in this section were written before the change was run.

**Hypothesis:** an explicit check for consequential uncertainty will improve human review recall without materially increasing unnecessary referrals or reducing task accuracy.

**Change:** the `uncertainty_check` prompt adds one section before the disposition rules. It asks the model to check for material conflicts, missing consequential information, unresolved ambiguity and unsupported assumptions. It also says that minor omissions do not require review. The rest of the prompt is identical to the baseline.

**Controlled variables:** model, reasoning effort, email content, output schema, duplicate detection, validation, development examples and scoring. Neither prompt contains few-shot examples.

**Expectations, not results:** the change targets C016 and C024. It is not designed to fix C026 or C004. The main risk is that clear tasks are referred for review.

**Decision rule, set before the run:** adopt the change only if all of these hold on the development examples:

- human review recall improves from 1/3
- missed work does not rise above 1/13
- exact task match does not fall below 11/13
- there is no more than one additional false-positive human review referral (the baseline had none), and there are zero processing failures.

Any additional unnecessary referral will be reported.

## Development results

| Metric | Mini baseline | Mini uncertainty check | Astra baseline (exploratory) |
| --- | ---: | ---: | ---: |
| Routing accuracy | 17/20 (85.0%) | 17/20 (85.0%) | 18/20 (90.0%) |
| Exact task match | 11/13 (84.6%) | 11/13 (84.6%) | 12/13 (92.3%) |
| Missed work | 1/13 (7.7%) | 1/13 (7.7%) | 1/13 (7.7%) |
| Review referrals | 0/13 (0.0%) | 0/13 (0.0%) | 1/13 (7.7%) |
| Duplicate precision | 3/3 (100.0%) | 3/3 (100.0%) | 3/3 (100.0%) |
| Duplicate recall | 3/3 (100.0%) | 3/3 (100.0%) | 3/3 (100.0%) |
| Human review precision | 1/1 (100.0%) | 1/1 (100.0%) | 2/3 (66.7%) |
| Human review recall | 1/3 (33.3%) | 1/3 (33.3%) | 2/3 (66.7%) |
| Processing failures | 0/20 | 0/20 | 0/20 |

**Decision:** the uncertainty check met every criterion except the first. Human review recall stayed at 1/3, so the change was not adopted and the original baseline was kept. Only the prediction for C004 changed, and it remained incorrect.

## Held-out results

Both Mini versions were frozen, then run on all 150 emails and scored on the same 20 held-out examples.

The Astra runs are a **supplementary, exploratory comparison**. They were conceived after the Mini held-out results had been examined. They used the same two prompts, reasoning effort, duplicate detection and scoring, and changed only the model.

| Metric | Mini baseline (primary) | Mini uncertainty check | Astra baseline | Astra uncertainty check |
| --- | ---: | ---: | ---: | ---: |
| Routing accuracy | 13/20 (65.0%) | 14/20 (70.0%) | 18/20 (90.0%) | 18/20 (90.0%) |
| Exact task match | 8/12 (66.7%) | 8/12 (66.7%) | 11/12 (91.7%) | 11/12 (91.7%) |
| Missed work | 4/12 (33.3%) | 4/12 (33.3%) | 1/12 (8.3%) | 1/12 (8.3%) |
| Review referrals | 0/12 (0.0%) | 0/12 (0.0%) | 0/12 (0.0%) | 0/12 (0.0%) |
| Duplicate precision | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) |
| Duplicate recall | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) |
| Human review precision | 2/3 (66.7%) | 2/2 (100.0%) | 3/3 (100.0%) | 3/3 (100.0%) |
| Human review recall | 2/4 (50.0%) | 2/4 (50.0%) | 3/4 (75.0%) | 3/4 (75.0%) |
| Processing failures | 0/150 (0.0%) | 0/150 (0.0%) | 1/150 (0.7%) | 1/150 (0.7%) |

Changes from the Mini baseline on held-out examples:

| Run | Improved | Worsened |
| --- | --- | --- |
| Mini uncertainty check | 1: C017 | 0 |
| Astra, both prompts | 5: C010, C017, C037, C090, C091 | 0 |

### Interpretation

- **The hypothesis was not supported.** Human review recall did not improve on either development or held-out examples.
- **The rise from 65% to 70% is one email.** C017 was no longer referred unnecessarily. This was not the intended effect, and it does not change the baseline decision, which was based on development results.
- **The prompt had wider effects than the scores show.** Across all 150 emails, the two Mini runs differed on 33 predictions, including 19 dispositions. Referrals to human review fell from 23 to 14. This alone does not show whether performance improved or deteriorated. The aim was to improve recall without materially increasing unnecessary referrals, not to raise the number of referrals. A fall could mean fewer unnecessary referrals, more missed reviews or both, and most of these emails are unlabelled.
- **Astra's advantage is larger but still uncertain.** It improved five emails, but three belong to one related group. The two Astra runs gave the same predictions on every held-out example, so they are not independent confirmation of each other.

### Could the differences be noise?

Yes, particularly for the two prompts. Each configuration was run once on the full dataset, with no repeated trials or significance tests. There is direct evidence of variation: in the three configurations run on both the development set and the full dataset, one of the 17 classified development emails changed each time (C095, C004 and C009). A one-email difference is therefore within the variation observed between runs.

## Failure analysis

Emails missed or changed on development and held-out examples show these patterns:

- **C004, hidden category change:** the Mini baseline predicted `contracts` and `special_offers`, while the uncertainty check predicted only `contracts` and lost the correct category, `special_offers`. Both fail the exact match, so the aggregate score hid the deterioration. In the later full run, the same prompt returned the correct answer, which also shows run-to-run variation.
- **C017, unnecessary referral:** the Mini baseline sent this completed offer update to human review. The uncertainty check and both Astra runs returned `no_action`.
- **C037, C090 and C091, missed invoices:** both Mini runs returned `no_action` for three booking-specific invoices from one hotel. Both Astra runs recovered them as `contract_queries`. Development example C026 showed the same pattern, but the tested change did not target it.
- **C010, missed referral:** both Mini runs returned `tasks`, while both Astra runs correctly chose `human_review`. This accounts for Astra's higher review recall.
- **C011, unresolved invoice uncertainty:** this forwarded invoice needed human review. Mini returned `no_action` and Astra returned `tasks`, so neither model recognised the uncertainty.
- **C104, supplier account administration:** both models returned `no_action` for an email confirming company and bank details. It accounts for Astra's only missed task.
- **C066, rejected response:** both Astra runs returned output that failed validation, so no prediction was saved. This follow-up to a meeting request is unlabelled, so the failure did not affect held-out scores.

**Structural and business rule validity are different.** Structured output ensures that a response has the right fields and allowed values. It does not ensure that they make sense together. For example, `tasks` with no categories fits the output schema but breaks the routing rules. The C066 response passed the schema check and then failed the business rules. The rejected response was not retained, so the exact invalid combination is unknown.

## Cost and latency

Tokens and times below are measured. Costs are **estimates**, not billed amounts.

| Full run | Input tokens | Cached input | Output tokens | Elapsed | Median latency | P95 latency | Estimated cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Mini baseline | 224,119 | 2,048 | 17,449 | 191.4 s | 1.10 s | 2.71 s | $0.2452 |
| Mini uncertainty check | 240,069 | 14,720 | 18,272 | 188.1 s | 1.09 s | 2.63 s | $0.2523 |
| Astra baseline | 224,119 | 6,000 | 3,276 | 279.2 s | 1.81 s | 2.90 s | $1.8784 |
| Astra uncertainty check | 240,069 | 102,232 | 3,226 | 271.3 s | 1.74 s | 2.73 s | $1.2726 |

Each full run made 145 model calls. Input totals include cached tokens, and output totals include reasoning tokens. Latency is measured per call, including any retries, and P95 uses the nearest-rank method. The three development runs cost an estimated $0.24 in total, bringing all seven runs to about **$3.89**, excluding any cache-write charges.

Assumed standard prices per million tokens, with links to the official sources:

| Model | Input | Cached input | Output |
| --- | ---: | ---: | ---: |
| [GPT-5.4 Mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) | $0.75 | $0.075 | $4.50 |
| [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra) | $8.00 | $0.40 | $40.00 |

```text
cost = (uncached input x input rate + cached input x cached rate + output x output rate) / 1,000,000
```

Reasoning tokens are already part of the output count and are not charged twice.

**Caching distorts the comparison.** The Astra uncertainty check appears cheaper than the Astra baseline only because 102,232 of its input tokens were cached, compared with 6,000. Without caching, they would cost about $2.05 and $1.92. Cache use depends on factors such as run timing, so it should not be treated as a benefit of the prompt.

**Trade-off:** Astra cost roughly five to eight times as much as Mini per full run, and its median call was about 0.7 seconds slower. The absolute difference was between about $1.02 and $1.63 for 150 emails. For an inbox processed in the background, the latency difference is unlikely to matter. A missed supplier request could cost far more than the extra inference, but that cost was not measured and the evidence for fewer missed requests is limited to this small sample.

## Few-shot examples

No few-shot examples were used, so no development examples were excluded. The agreed policy for any future use is as follows. Only development examples may be used in prompts. Each one used, together with its related group, is excluded from development scoring because the model has seen its answer or a close equivalent. Reports must list the excluded IDs and show the smaller denominator. Versions must be compared on the same remaining development IDs. The held-out denominator is unaffected.

## Label exposure

A previous AI-assisted review session exposed all 40 reference labels. Development restarted in a fresh session without them, using only the generated development labels. The candidate ran the held-out evaluation separately after both Mini versions were frozen.

This reduces the risk of leakage but cannot prove that earlier exposure had no influence. The content of all 150 emails, without labels, was also available when groups and duplicate rules were designed. Held-out results are therefore not a fully blind test.

## Limitations

- **Small sample:** only 40 examples are labelled and 20 are held out. One held-out email changes routing accuracy by five percentage points.
- **Related examples:** the held-out set contains related emails, so it has fewer than 20 independent cases. Three of Mini's four missed tasks are invoices from one group.
- **Variation:** model output changed between runs, and there were no repeated full runs or significance tests.
- **Rare outcomes:** some metrics have very small denominators, including two duplicates and four review cases.
- **Split:** four examples were reserved for development, so the split is not fully random. Emails that share only a generic template can fall into different partitions.
- **Label exposure:** earlier exposure to the labels was mitigated but cannot be ruled out as an influence.
- **Duplicate detection:** paraphrased repeats, repeats from another sender address and reordered attachments are missed.
- **Coverage:** the 110 unlabelled predictions were not checked for correctness. Results may not represent future traffic, and there is no live mailbox or production integration.
- **Interrupted runs:** progress is saved, but a run cannot resume automatically.

## Conclusion

The original Mini baseline remains the primary complete output, because the tested change did not meet the rule set in advance.

Astra merits further investigation because it missed fewer task emails in this sample. Before any production adoption, it needs a larger, independently labelled evaluation set that has not influenced earlier decisions, repeated runs, and a resolution for responses that fail validation. The same evidence would be needed for Mini, whose missed work was high on this sample.
