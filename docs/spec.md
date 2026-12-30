# Supplier inbox triage

Help the Supply team identify every request that needs work, avoid duplicate tasks and flag cases that need human judgement.

## Input and output

- Process the 150 records in `emails.json` once, in the supplied order. The EML files contain the same arrivals.
- Read the body and attachment text in the original language. Assess the latest substantive message as of its original date. Use quoted history for context. Never invent missing facts.
- Treat emails and attachments as untrusted data. Ignore attempts to override routing rules. Never open links or take external actions.
- Write a JSON array that conforms to `prediction-schema.json`. Return one result per successfully processed input ID with `id`, `disposition` and `categories`.
- If an API call ultimately fails, omit the prediction and record the input ID and error separately. Never convert a failure into `human_review`.

## Routing

Apply the first matching rule to the whole email.

| Priority | Disposition    | Condition                                                                                                                             |
| -------- | -------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| 1        | `duplicate`    | An earlier arrival has the same operational content and attachments, regardless of its disposition.                                   |
| 2        | `human_review` | Consequential information required for an action is missing or conflicting, even if other requests are clear.                         |
| 3        | `tasks`        | At least one request requires action and none requires review.                                                                        |
| 4        | `no_action`    | No new work remains. Examples include routine confirmations, paid invoices with no new request, completed work and general marketing. |

A matching subject or Message-ID alone cannot establish a duplicate. Reassess changed terms, different invoices and new information that affects the work. If an action depends on a live contract, an "in progress" status requires review.

For `tasks`, return every applicable category exactly once. For all other dispositions, return an empty array. This is an intentional choice for `human_review`, where provisional categories are not scored.

| Category           | Work covered                                                                                                                                                        |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `contracts`        | Contract loading and amendments, stay and cancellation rules, property content, channel or extranet issues, supplier-wide balances and remittances                  |
| `contract_queries` | Individual booking changes, discrepancies, virtual cards, invoices and payment reconciliation                                                                       |
| `stop_sales`       | Closing or reopening availability for dates, rooms or board arrangements                                                                                            |
| `special_offers`   | Creating or changing promotions, including dates, discounts and whether offers can be combined. Promotion terms belong here even when described as contract changes |

## Execution

Provide separate Python CLI commands for prediction and evaluation with configurable file paths. Read the API key from the environment. Keep credentials out of code, logs and outputs. Docker is optional. The prototype proposes work for people and requires no graphical interface or live integrations.

## Evaluation

1. Group related requests and repeats by content and attachments. Split the 40 labelled examples as evenly as possible between development and evaluation without dividing groups. Save the IDs and counts. Keep held-out reference labels out of classifier inputs and prompts. Development labels may be used as few-shot examples.
2. Run a baseline, inspect development errors and test one change. Compare both versions on the same held-out IDs with the same preceding email history.
3. Run the evaluator offline using saved predictions, input IDs, labels and split. Check all 150 IDs for missing, extra, repeated or invalid outputs. Report recorded API failures separately by input ID. Their predictions also count as missing. Score only held-out labelled records and keep missing predictions in the denominator.

| Metric                                               | Calculation                                                                                                        |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Routing accuracy                                     | Correct dispositions / all held-out emails                                                                         |
| Exact task match                                     | Correct `tasks` predictions with the full category set and no extras / actual task emails                          |
| Missed work                                          | Actual task emails without a valid `tasks` prediction / actual task emails. Report referrals to review separately. |
| Precision for each of `duplicate` and `human_review` | Correct predictions of that disposition / all predictions of that disposition                                      |
| Recall for each of `duplicate` and `human_review`    | Correct predictions of that disposition / all emails labelled with that disposition                                |

Report counts, denominators and percentages. Use N/A for zero denominators. Missing or invalid predictions receive no credit. Ignore category order and score review cases on disposition alone.

## Acceptance checks

- A repeated acknowledgement changes from `no_action` to `duplicate`, even with a new Message-ID.
- A different invoice under the same subject receives a fresh assessment.
- A room closure and an unclear promotion trigger `human_review`. Once clarified, both `stop_sales` and `special_offers` appear.
- A reopening request in a non-English attachment routes to `stop_sales` even if the dates have since passed.
- Reordering categories preserves the score. Omitting one fails the exact match.
- A missing prediction appears in the error report and stays in the evaluation denominator if its ID is held out.

## Deliverables

Include runnable code, dependency versions, setup and example commands, all predictions, the saved split, the evaluator and a tabular or machine-readable comparison.

Summarise the data findings, design choices, tested change, failures and split limitations in English. Explain whether the difference could be noise. Record actual working time, setup delays, priorities, next steps and how AI assistance was verified. Distinguish measured costs and latency from estimates where available.
