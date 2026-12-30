# Evaluation methodology

Status: the split is frozen and the development baseline has been measured. The improved version and the held-out set have not been run.

## Development and evaluation split

`src/split.py` divides the 40 labelled examples as evenly as complete groups allow, aiming for about 20 in each partition. It accepts label IDs only when choosing partitions, so reference answers cannot affect the result.

**Why groups matter:** near-identical emails in both partitions would let development examples reveal evaluation answers. Emails are grouped when they are:

- the same content, found by the duplicate detector
- the same conversation, support case or request, including reminders and translations
- successive notices from one supplier about the same property or programme, with similar text.

These links were reviewed by reading email content, and each has a recorded reason in `data/split_config.json`. Grouped emails are not necessarily duplicates: different invoices from one hotel are grouped but remain separate tasks. A shared subject, contact detail, signature, legal notice or generic template does not create a group.

**Assignment:** four reserved examples and their groups go to development. The remaining groups are shuffled with a fixed seed, then placed largest first in the smaller partition. The manifest records the IDs, groups, counts and seed, but no answers.

**Confirmed split:** generated with seed 42 and independently verified. It must not be regenerated or changed.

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

## Baseline and controlled improvement

1. Run the baseline and inspect errors on development examples only.
2. Choose one change based on those errors. Keep the model, inputs and duplicate detection the same unless one of them is the change being tested.
3. Freeze both versions before viewing any held-out result.
4. Score both on the same held-out IDs, with the same preceding arrivals available for duplicate detection.
5. Report the metrics alongside the number of emails that improved and worsened. Do not make further changes based on held-out results.

## Development baseline: measured results

One run on 20 development examples, using `gpt-5.4-mini`, low reasoning effort and the `baseline` prompt. The full output is in `outputs/baseline-development`.

| Metric | Count | Result |
| --- | ---: | ---: |
| Routing accuracy | 17/20 | 85.0% |
| Exact task match | 11/13 | 84.6% |
| Missed work | 1/13 | 7.7% |
| Review referrals | 0/13 | 0.0% |
| Duplicate precision | 3/3 | 100.0% |
| Duplicate recall | 3/3 | 100.0% |
| Human review precision | 1/1 | 100.0% |
| Human review recall | 1/3 | 33.3% |

The run made 17 model calls with no failures and took 23.1 seconds. It used 22,252 input tokens and 1,453 output tokens, including 1,070 reasoning tokens. Median call latency was 1.06 seconds.

**Observed errors:** four emails were wrong, including one with the correct disposition but an extra category.

| Email | Expected | Predicted | Pattern |
| --- | --- | --- | --- |
| C016 | `human_review` | `no_action` | The latest message conflicts with the attachment |
| C024 | `human_review` | `tasks` | A clear request hides missing details needed to act |
| C026 | `tasks` | `no_action` | A forwarded invoice was not treated as work |
| C004 | `tasks` | `tasks` | `contracts` was added to a promotion change |

## Controlled experiment: uncertainty check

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

**Interpretation:** only three development examples need review, so one email changes recall by 33.3 percentage points. The change was also chosen using these errors, which favours it on development data. Model output can vary between runs, so a small difference may be noise.

**Improved results:** not yet measured.

## Few-shot examples

Only development examples may be used in prompts. Each one used, together with its related group, is excluded from development scoring because the model has seen its answer or a close equivalent. Reports must list the excluded IDs and show the smaller denominator. Versions must be compared on the same remaining development IDs. The held-out denominator is unaffected.

## Label exposure

A previous AI-assisted review session exposed all 40 reference labels. Development restarted in a fresh session without them, and only the generated development labels will be available. The final held-out evaluation will be run separately once both versions are frozen.

This reduces the risk of leakage but cannot prove that earlier exposure had no influence. The content of all 150 emails, without labels, was also available when groups and duplicate rules were designed. Held-out results are therefore not a fully blind test.

## Limitations

- **Small sample:** with 20 held-out examples, one email changes routing accuracy by five percentage points. Small differences may be noise.
- **Rare outcomes:** partitions are not balanced by disposition, so some metrics may have very small denominators or return N/A.
- **Reserved examples:** the split is not fully random, and moving these groups to development may leave fewer duplicates to evaluate.
- **Grouping judgement:** emails that share only a generic template or supplier can fall into different partitions, so some similarity may remain.
- **Coverage:** results describe the labelled sample and may not represent all 150 emails or future traffic.
