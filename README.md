# Supplier inbox triage

A command-line prototype that reads supplier emails and proposes how the Supply team should handle each one.

## Project overview

Supplier emails mix contract changes, stop sales, invoices, promotions, repeats and messages that need no action. The aim is to surface every request that needs work, avoid duplicate tasks and refer unclear cases to a person.

Each email receives one disposition: `duplicate`, `human_review`, `tasks` or `no_action`. Tasks also receive one or more of `contracts`, `contract_queries`, `stop_sales` and `special_offers`. The full rules are in the [specification](docs/spec.md).

The prototype proposes work for human operators. It does not open links, reply to suppliers or change any system.

**Main limitations:** it was scored on only 20 held-out emails, it processes a saved file instead of a live mailbox, and its primary run missed 4 of 12 held-out task emails.

## Approach

```mermaid
flowchart LR
    A[emails.json] --> B[Duplicate detection]
    B -->|Matches earlier email| P[predictions.json]
    B -->|New content| C[LLM classification]
    C --> V[Pydantic validation]
    V -->|Valid| P
    C -->|API failure| F[failures.json]
    V -->|Invalid| F
    P --> E[Offline evaluation]
    F --> E
    L[Labels and split] --> E
    E --> R[Evaluation report]
```

1. **Duplicate detection** compares sender, normalised body and attachment text with earlier arrivals. It is deterministic and needs no model call.
2. **Classification** sends each remaining email to the OpenAI Responses API and requests structured output. The model has no tools, and supplier text is treated as untrusted data.
3. **Validation** checks the business rules. Failures are recorded separately and never converted into `human_review`.
4. **Evaluation** is a separate offline command that scores saved predictions.

A synchronous pipeline suits 150 emails: full runs took between three and five minutes, and arrival order stays simple to preserve. Agent frameworks were unnecessary because each email needs one decision and no actions. Retrieval was unnecessary because each email is assessed using its own text, quoted history and attachments. The reasons and trade-offs are in the [decision log](docs/decisions.md).

## Quick start

Requires Python 3.11 or later. Development and testing used Python 3.13. Run all commands from the repository root.

**1. Add the supplied data.** These files are not in Git:

| File | Needed for |
| --- | --- |
| `data/emails.json` | Predictions and evaluation |
| `data/labelled_examples.json` | Held-out evaluation and recreating development labels |

**2. Create and activate a virtual environment.**

```powershell
# Windows PowerShell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

```bash
# macOS or Linux
python3 -m venv .venv
source .venv/bin/activate
```

**3. Install the project.** Runtime versions are pinned in [`pyproject.toml`](pyproject.toml).

```shell
python -m pip install -e ".[dev]"
```

**4. Add an API key, only if generating new predictions.** Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. The file is loaded automatically and ignored by Git. A variable already set in the environment takes precedence over `.env`.

## Reproducing existing results

This is the recommended starting point. It scores the submitted predictions without an API key, model calls or cost. It needs both supplied data files.

```shell
python -m src.evaluation --mode held-out --predictions outputs/baseline-full/predictions.json --failures outputs/baseline-full/failures.json --report outputs/reproduced/baseline-full.json
```

The report should match the submitted one. This command prints nothing if they are identical:

```shell
git diff --no-index outputs/baseline-full/evaluation.json outputs/reproduced/baseline-full.json
```

To score another full run, replace `baseline-full` throughout with `uncertainty-check-full`, `astra-baseline-full` or `astra-uncertainty-check-full`. Writing to `outputs/reproduced/` leaves the submitted evidence unchanged.

## Generating new predictions

**These commands call the OpenAI API and incur cost.** Estimated costs are based on the submitted runs.

```shell
# 20 development emails, 17 model calls, about $0.02
python -m src.pipeline --mode development --output-dir outputs/new-development

# All 150 emails, 145 model calls, about $0.25
python -m src.pipeline --mode full --output-dir outputs/new-full
```

| Option | Default | Notes |
| --- | --- | --- |
| `--model` | `gpt-5.4-mini` | The comparison used `gpt-6.3-astra`, at about $1.27 to $1.88 per full run |
| `--reasoning-effort` | `low` | Passed to the API |
| `--prompt` | `baseline` | Or `uncertainty_check` |
| `--emails`, `--manifest` | Files in `data/` | Configurable input paths |

Each run writes `predictions.json`, `failures.json` and `metadata.json`, which records settings, tokens and latency. A run will not start if its output directory already contains results. Progress is saved after each email, but an interrupted run cannot be resumed.

Development scoring is offline but needs `data/dev_labels.json`, which is not in Git. The first command below recreates it from the supplied labels. It also rewrites the split manifest, which should be unchanged with the same inputs and configuration.

```shell
python -m src.split
git diff --exit-code data/split_manifest.json
python -m src.evaluation --mode development --predictions outputs/new-development/predictions.json --failures outputs/new-development/failures.json --report outputs/new-development/evaluation.json
```

## Testing

```shell
python -m pytest
```

All 222 tests pass. They use synthetic emails and labels. OpenAI requests go through the real SDK with an in-memory transport, network access is blocked, and the real `.env` file is never read.

Passing tests show that the software behaves as specified. They do not show that the model classifies emails correctly, which is measured separately below.

## Results summary

Held-out results for the four full runs:

| Run | Routing accuracy | Exact task match | Missed work | Review recall | Failures | Estimated cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **GPT-5.4 Mini, baseline (primary)** | 13/20 (65%) | 8/12 | 4/12 | 2/4 | 0/150 | $0.25 |
| GPT-5.4 Mini, uncertainty check | 14/20 (70%) | 8/12 | 4/12 | 2/4 | 0/150 | $0.25 |
| GPT-6.3 Astra, baseline (supplementary) | 18/20 (90%) | 11/12 | 1/12 | 3/4 | 1/150 | $1.88 |
| GPT-6.3 Astra, uncertainty check (supplementary) | 18/20 (90%) | 11/12 | 1/12 | 3/4 | 1/150 | $1.27 |

The tested prompt change failed its development acceptance rule, so the original baseline remains the primary submission: [`outputs/baseline-full/predictions.json`](outputs/baseline-full/predictions.json). The Astra comparison was added after the Mini held-out results had been seen, so it is exploratory. With 20 held-out emails, one email is worth five percentage points, and small differences could be noise.

See the [evaluation report](docs/evaluation.md) for the method, failure analysis, costs and limitations.

## Repository structure

```text
data/
  prediction-schema.json   Supplied output schema
  split_config.json        Seed, reserved IDs and reviewed groups
  split_manifest.json      Saved development and held-out IDs
docs/
  spec.md                  Requirements and routing rules
  decisions.md             Engineering decisions and production considerations
  evaluation.md            Experiment report
outputs/                   Predictions, failures, metadata and scores for seven runs
src/
  pipeline.py              Prediction command
  evaluation.py            Evaluation command
  split.py                 Split command
  classification.py        OpenAI request and response handling
  deduplication.py         Duplicate detection
  prompts.py               Prompt variants
  models.py                Validation rules
  files.py                 JSON file handling
tests/                     Automated tests
```

## Submission notes

**Working time:** approximately 2 hours 30 minutes end to end, including investigation, specification, implementation, testing, experiments and documentation.

**Setup:** minor Git line-ending and environment configuration, with no major delays.

**Priorities:** reproducible evaluation, reliable routing and duplicate detection, visible failures, controlled experiments, and code that is easy to run and understand. Docker was optional and was not included.

**AI assistance:** I used Claude Code extensively to implement the application, write tests and produce documentation. I used ChatGPT and Codex to analyse requirements, challenge architectural decisions, coordinate implementation, independently review code and investigate evaluation results. OpenAI models produced the classifications being evaluated.

I directed the development process, selected the experimental approach, reviewed the resulting implementation and executed the live model experiments. I verified AI-assisted work through automated tests, independent checks and measured evaluation results. I am responsible for the final submission.

An earlier AI-assisted session exposed the reference labels. The [evaluation report](docs/evaluation.md#label-exposure) explains the effect and mitigation.

**Next steps:**

1. Expand the independently labelled evaluation set.
2. Investigate invoice interpretation and ambiguous supplier requests.
3. Record safe diagnostics for rejected model responses.
4. Compare operating cost with the value of recovered work.
5. Add production monitoring and human feedback.
