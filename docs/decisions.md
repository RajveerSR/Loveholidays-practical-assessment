# Engineering decisions

Status: agreed before implementation. Approaches below are proposals until measured results are recorded.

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

### Proposed baseline model
- **Choice:** `gpt-5.4-mini` with low reasoning effort. The model remains configurable.
- **Why:** a smaller model is a proportionate starting point within the $25 API budget. Its accuracy, cost and latency on this task are unmeasured.
- **Context:** the model receives the current email, metadata, quoted history and attachment text, but no other arrivals.
- **Trade-off:** a clarification that neither quotes nor restates the original request may need human review.

### Structured outputs and Pydantic validation
- **Why:** structured outputs constrain the response format. Pydantic will also enforce rules the supplied schema allows to be broken, such as `tasks` without categories or categories on other dispositions. Repeated IDs are checked across the collection.
- **Trade-off:** valid structure does not mean a correct decision, so evaluation remains necessary.

### Explicit processing failures
- **Rule:** if an API call ultimately fails, omit the prediction and record its ID and error. Never convert it to `human_review`.
- **Duplicates:** a copy of a failed original remains a `duplicate`, but the failure report must identify both IDs so the work stays visible.
- **Trade-off:** output may be incomplete, but failures are not disguised as decisions.

## Evaluation

### Group-aware split
- **Target:** about 20 development and 20 evaluation examples, using a fixed seed and keeping related requests and duplicates together.
- **Grouping:** thread links, operational references and text similarity suggest candidate groups. Similarity thresholds are not proof and need checking.
- **Exclusions:** contact details, signatures, footers and boilerplate do not establish a relationship. An initial check wrongly linked two pairs through shared telephone numbers and a regulation number.
- **Trade-off:** reserving some examples for development makes the split non-random. With about 20 held-out examples, results will be noisy and rare dispositions may have no cases.

### Independent deterministic evaluation
- **Why:** the evaluator will run offline on saved files, separately from the classifier, so scores can be reproduced without API calls.
- **Rule:** missing, invalid and repeated predictions earn no credit and stay in accuracy, recall and task denominators. Precision counts valid predictions only. Zero denominators return N/A.
- **Invalid configuration:** duplicate or inconsistent input, label and held-out IDs raise a `ValueError` before scoring, because they could silently change denominators.
- **Invalid predictions:** malformed classifier output is a result to measure, so it is reported and scored without credit while evaluation continues. An entry without a usable ID is reported by its position.
- **Reference labels:** these are not validated as predictions, because `human_review` labels may contain provisional categories.
- **Few-shot examples:** examples used in the prompt, and their related groups, are excluded from development scoring. Reports must show the smaller denominator.

### Label exposure
- **Disclosure:** a previous AI-assisted review session exposed all 40 reference labels. A fresh development session was then started without them.
- **Control:** held-out labels will be excluded from classifier development. Both approaches will be frozen before held-out evaluation.
- **Limitation:** a fresh session reduces the risk of leakage but cannot prove that earlier exposure had no influence on the design.

## Execution

### CLI first
- **Why:** separate prediction and evaluation commands meet the requirement without a service or interface.
- **Later:** Docker is optional and will be considered once the baseline works.
