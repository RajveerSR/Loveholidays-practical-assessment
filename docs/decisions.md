# Engineering decisions

Decisions up to and including Execution were made before the held-out results were known. Conclusions drawn from the experiments, and proposals for production, are kept in separate sections at the end.

## Input and duplicates

### Read the supplied JSON
- **Why:** `emails.json` and the EML files contain the same arrivals. All 41 attachments, across 39 emails, already include extracted text.
- **Trade-off:** any extraction errors in the JSON are inherited.

### Preserve arrival order
- **Why:** a duplicate is defined by an earlier arrival, so array position decides which record is the original. Email dates are not used for ordering.
- **Trade-off:** records are processed as one sequence, which is adequate for 150 emails.

### Detect duplicates before classification
- **Rule:** the sender address, normalised body and attachment text must all match. Each duplicate refers to the first matching arrival.
- **Evidence:** a read-only check of `emails.json` matched all five known pairs: four exactly, and one after link normalisation. Subjects and Message-IDs are not required: 20 groups of emails share a subject, the largest containing nine, and one exact pair has different Message-IDs.
- **Why:** the check is repeatable, needs no API calls and reserves the model for judgement.
- **Trade-off:** a legitimate repeat from another sender address is missed and may create a second task. This is preferred to merging identical short acknowledgements from different suppliers. Small wording changes also prevent a match.

### Preserve operational content
- **Rule:** keep quoted history, operational URLs, dates, amounts and booking references. Normalise only whitespace, line endings and the links below.
- **Evidence:** removing quoted history can create false duplicates. Some notices from the same sender differ mainly in hotel, date or discount.
- **Attachments:** C090 and C091 have almost identical bodies, differing only by one minute in a quoted timestamp. Their attached invoices contain different booking references, invoice numbers and amounts (EUR 794.26 and EUR 773.92). They are separate requests, which is why attachment text is part of the rule.
- **Trade-off:** any difference in quoted headers prevents a match, even if the request is otherwise unchanged.

### Normalise preference and unsubscribe links only
- **Evidence:** C057 and C058 differ only in these two links.
- **Rule:** ignore a URL only when adjacent text clearly identifies its purpose. All other URLs remain significant.
- **Trade-off:** unfamiliar or untranslated footer wording may leave a repeat undetected.

## Classification

### Baseline model
- **Choice:** `gpt-5.4-mini` with low reasoning effort. The model remains configurable.
- **Why:** a smaller model is a proportionate starting point within the $25 API budget. Its accuracy, cost and latency on this task were unknown when it was chosen. Measured results are in the [evaluation report](evaluation.md).
- **Prompt:** the zero-shot baseline follows the routing rules in the specification and contains no examples. Each run records the prompt hash.
- **Duplicates:** the model cannot return `duplicate`, because earlier arrivals are checked in code.
- **Safety:** supplier content is sent as JSON data, separate from the instructions, and the model has no tools. This limits prompt injection but cannot rule it out.
- **Context:** the model receives the current email, metadata, quoted history and attachment text, but no other arrivals.
- **Trade-off:** a clarification that neither quotes nor restates the original request may need human review.

### Structured outputs and Pydantic validation
- **Why:** structured outputs constrain the response format. Pydantic also enforces rules the supplied schema allows to be broken, such as `tasks` without categories or categories on other dispositions. Repeated IDs are checked across the collection.
- **Trade-off:** valid structure does not mean a correct decision, so evaluation remains necessary.

### Explicit processing failures
- **Rule:** if an API call ultimately fails, omit the prediction and record its ID and error. Never convert it to `human_review`.
- **Retries:** timeouts, connection errors, rate limits and server errors are retried up to twice by the SDK. Refused, truncated or rule-breaking responses are recorded as failures without another attempt.
- **Interruptions:** results are saved after every email, and each file is replaced only once its new version is fully written. `metadata.json` stays `incomplete` until the run finishes.
- **Existing results:** a run will not start in a directory that already contains results, whether complete or not.
- **Limits:** an interrupted run cannot be resumed, so a new run repeats its model calls. The email in progress is lost, and a sudden stop between file writes can leave the metadata one email behind.
- **Token counts:** figures the API does not report are saved as `null`, not zero.
- **Error text:** only the error type and status are saved, because API messages may repeat credentials or email content.
- **Duplicates:** a copy of a failed original remains a `duplicate`, and the failure report identifies both IDs so the work stays visible.
- **Trade-off:** output may be incomplete, but failures are not disguised as decisions.

## Evaluation

### Group-aware split
- **Result:** 20 development and 20 evaluation examples in 33 groups, assigned with seed 42 and now frozen.
- **Grouping:** text similarity, thread links and shared references were used only to find candidates. Ambiguous candidates were read, and accepted groups are listed with reasons in `data/split_config.json`. Exact duplicates are added by the duplicate detector.
- **Why:** a reviewed list is easier to inspect and reproduce than a similarity algorithm. The drawback is that it applies only to this dataset and relies on judgement.
- **Exclusions:** contact details, signatures, footers and boilerplate do not establish a relationship. An initial check wrongly linked two pairs through shared telephone numbers and a regulation number.
- **Trade-off:** reserving some examples for development makes the split non-random. With 20 held-out examples, results are noisy and rare dispositions have few cases.

### Independent deterministic evaluation
- **Why:** the evaluator runs offline on saved files, separately from the classifier, so scores can be reproduced without API calls.
- **Rule:** missing, invalid and repeated predictions earn no credit and stay in accuracy, recall and task denominators. Precision counts valid predictions only. Zero denominators return N/A.
- **Invalid configuration:** duplicate or inconsistent input, label and held-out IDs raise a `ValueError` before scoring, because they could silently change denominators.
- **Invalid predictions:** malformed classifier output is a result to measure, so it is reported and scored without credit while evaluation continues. An entry without a usable ID is reported by its position.
- **Reference labels:** these have their own validation, separate from predictions, because `human_review` labels may contain provisional categories.
- **Few-shot examples:** none were used. Any future examples, and their related groups, must be excluded from development scoring, with the smaller denominator shown.

### Label exposure
- **Disclosure:** a previous AI-assisted review session exposed all 40 reference labels. A fresh development session was then started without them.
- **Control:** held-out labels were excluded from classifier development, and both Mini versions were frozen before held-out evaluation.
- **Limitation:** a fresh session reduces the risk of leakage but cannot prove that earlier exposure had no influence on the design.

## Execution

### CLI first
- **Why:** separate prediction and evaluation commands meet the requirement without a service or interface.
- **Credentials:** the prediction command loads `.env` from the project root. Variables already set in the environment take precedence. Evaluation never loads it.
- **Outputs:** each run uses its own directory under `outputs/`.
- **Docker:** it was optional and was left out to prioritise evaluation. The prototype needs only Python and three pinned packages.

## Conclusions after the experiments

- **Keep the original baseline:** the uncertainty check did not improve human review recall on development examples, so it failed the rule set in advance. Its one-email held-out gain did not change that decision.
- **Treat Astra as exploratory:** the comparison was conceived after the Mini held-out results had been seen. It missed fewer tasks, but does not replace the primary submission.
- **Keep validation strict:** one Astra response in each full run was rejected by the business rules. Recording the failure was preferable to guessing an answer, but the rejected response was not kept, which limits diagnosis.

Evidence and limitations are in the [evaluation report](evaluation.md).

## Production considerations

These are proposed extensions. None of them exists in the prototype unless stated.

- **Delivery-level idempotency:** give each arrival a stable identifier, so that the same delivery is not processed twice after a retry or redelivery.
- **Business-level duplicate detection:** use operational content and attachments to recognise equivalent requests that arrive under different identifiers. The prototype already does this within one input file. Production would need to compare against stored earlier arrivals.
- **Downstream side effects:** neither check alone prevents a repeated action if a failure occurs between creating a task and recording it. Task creation would need durable enforcement, such as a stored idempotency key with a unique constraint.
- **Durable processing:** store each arrival and its status so that work can resume after an interruption. A simple database table may be enough at low volume. The prototype already limits API retries to two.
- **Unresolved failures:** move emails that still fail after bounded retries to a dead-letter list with an owner, an alert and a way to reprocess them.
- **Human review:** give reviewers the email, the proposed decision and the reason for referral, with an escalation route for urgent or overdue cases.
- **Monitoring:** track missed actions found through sampling, review rates, validation failures, model latency and token spending. Alert on sudden changes.
- **Versioning and rollback:** record the prompt and model version for every decision, run a regression evaluation before each change and keep the previous version available. The prototype already records the model and prompt hash.
- **Labels and feedback:** record reviewer corrections, resolve disagreements between labellers and use the results to expand the evaluation set. Keep a separate set that is never used for tuning.
- **Secrets:** replace the local `.env` file with a managed secret store, restricted access and key rotation.
