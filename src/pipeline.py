"""Command that routes supplied emails and saves predictions, failures and metadata."""

import argparse
import hashlib
import os
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from dotenv import load_dotenv
from pydantic import ValidationError

from src.classification import (
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    ClassificationResult,
    classify,
    create_client,
)
from src.deduplication import find_duplicates
from src.files import read_partition, read_records, repeated_ids, write_json
from src.models import Email, Prediction
from src.prompts import PROMPTS

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
OUTPUT_FILES = ("predictions.json", "failures.json", "metadata.json")
TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens")


@dataclass(frozen=True)
class RunResult:
    predictions: list[dict[str, Any]]
    failures: list[dict[str, Any]]
    duplicates: dict[str, str]
    calls: list[dict[str, Any]]


def run(
    emails: Sequence[Mapping[str, Any]],
    classify_email: Callable[[Mapping[str, Any]], ClassificationResult],
    selected_ids: Collection[str] | None = None,
    on_progress: Callable[[RunResult], None] = lambda result: None,
) -> RunResult:
    """Route emails in arrival order, optionally limited to selected IDs.

    Duplicates are always found across all arrivals, so a selected email is still
    compared with earlier ones that were not selected. Progress is reported before the
    first email, so an unwritable destination is found before any cost, and after each one.
    """
    all_duplicates = find_duplicates(emails)
    result = RunResult(predictions=[], failures=[], duplicates={}, calls=[])
    on_progress(result)

    for email in emails:
        email_id = email["id"]
        if selected_ids is not None and email_id not in selected_ids:
            continue
        if email_id in all_duplicates:
            result.duplicates[email_id] = all_duplicates[email_id]
            prediction = Prediction(id=email_id, disposition="duplicate", categories=[])
            result.predictions.append(prediction.model_dump())
            on_progress(result)
            continue

        outcome = classify_email(email)
        result.calls.append({"id": email_id, **outcome.call})
        if outcome.prediction is not None:
            result.predictions.append(outcome.prediction.model_dump())
        else:
            # Copies are still duplicates, so they are listed here to keep the work visible.
            copies = [copy for copy, original in all_duplicates.items() if original == email_id]
            result.failures.append(
                {"id": email_id, "error": outcome.error, "duplicate_ids": copies}
            )
        on_progress(result)
    return result


def load_emails(path: Path) -> list[dict[str, Any]]:
    emails = read_records(path)
    for position, email in enumerate(emails):
        try:
            Email.model_validate(email)
        except ValidationError as error:
            fields = sorted({str(detail["loc"][0]) for detail in error.errors()})
            raise ValueError(
                f"Invalid email at position {position}: check {', '.join(fields)}"
            ) from None
    repeated = repeated_ids(email["id"] for email in emails)
    if repeated:
        raise ValueError(f"Duplicate email IDs: {', '.join(repeated)}")
    return emails


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("development", "full"), default="development")
    parser.add_argument("--emails", type=Path, default=Path("data/emails.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/split_manifest.json"))
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="a new directory, such as outputs/baseline"
    )
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    parser.add_argument("--prompt", choices=tuple(PROMPTS), default="baseline")
    options = parser.parse_args(arguments)

    output_paths = [options.output_dir / name for name in OUTPUT_FILES]
    if any(path.exists() for path in output_paths):
        raise SystemExit(f"Run not started: {options.output_dir} already contains results")
    try:
        emails = load_emails(options.emails)
        selected_ids = (
            read_partition(
                options.manifest, "development_ids", [email["id"] for email in emails]
            )
            if options.mode == "development"
            else [email["id"] for email in emails]
        )
    except (OSError, ValueError) as error:
        raise SystemExit(f"Run not started: {error}") from None

    # Variables already set in the environment take precedence over the file.
    # The encoding also accepts the byte order mark that some Windows editors add.
    load_dotenv(ENV_FILE, override=False, encoding="utf-8-sig")
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        raise SystemExit("Run not started: set OPENAI_API_KEY in .env or the environment")
    client = create_client()

    prompt = PROMPTS[options.prompt]
    settings = {
        "mode": options.mode,
        "model": options.model,
        "reasoning_effort": options.reasoning_effort,
        "prompt_variant": options.prompt,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    started = perf_counter()

    def save(result: RunResult, status: str = "incomplete") -> None:
        summary = _summarise(result, arrivals=len(emails), selected=len(selected_ids))
        elapsed = round(perf_counter() - started, 3)
        metadata = {"status": status, **settings, "elapsed_seconds": elapsed, **summary}
        for path, value in zip(output_paths, (result.predictions, result.failures, metadata)):
            write_json(path, value)

    try:
        result = run(
            emails,
            lambda email: classify(
                client, email, options.model, options.reasoning_effort, prompt
            ),
            set(selected_ids),
            save,
        )
        save(result, "completed")
    except KeyboardInterrupt:
        raise SystemExit(f"Run interrupted: completed work is in {options.output_dir}") from None
    except OSError as error:
        raise SystemExit(f"Run stopped because results could not be saved: {error}") from None

    counts = _summarise(result, len(emails), len(selected_ids))["counts"]
    print(", ".join(f"{name.replace('_', ' ')}: {count}" for name, count in counts.items()))
    for failure in result.failures:
        print(f"Failed {failure['id']}: {failure['error']}")
    print(f"Wrote results to {options.output_dir}")


def _summarise(result: RunResult, arrivals: int, selected: int) -> dict[str, Any]:
    totals: dict[str, int | None] = {}
    unavailable: dict[str, int] = {}
    for field in TOKEN_FIELDS:
        reported = [call[field] for call in result.calls if call[field] is not None]
        # A total of None means that no call reported this figure, unlike a measured zero.
        totals[field] = sum(reported) if reported else None
        unavailable[field] = len(result.calls) - len(reported)
    return {
        "counts": {
            "arrivals": arrivals,
            "selected": selected,
            "predictions": len(result.predictions),
            "duplicates": len(result.duplicates),
            "model_calls": len(result.calls),
            "failures": len(result.failures),
        },
        "token_totals": totals,
        "calls_without_token_count": unavailable,
        "duplicates": result.duplicates,
        "calls": result.calls,
    }


if __name__ == "__main__":
    main()
