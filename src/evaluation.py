"""Offline, deterministic scoring of saved predictions."""

import argparse
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from src.files import read_array, read_partition, read_records, repeated_ids, write_json
from src.models import Prediction, ReferenceLabel, is_usable_id

# Each mode maps to its manifest key and default label file.
MODES = {
    "development": ("development_ids", Path("data/dev_labels.json")),
    "held-out": ("evaluation_ids", Path("data/labelled_examples.json")),
}


def evaluate(
    predictions: Sequence[Any],
    labels: Sequence[Mapping[str, Any]],
    input_ids: Sequence[str],
    held_out_ids: Collection[str],
) -> dict[str, Any]:
    """Check all predictions against the input IDs and score held-out labelled records.

    Raise ValueError if the input, label and held-out IDs are inconsistent. Invalid
    predictions are reported instead, because they are results to be measured.
    """
    _check_configuration(input_ids, [label["id"] for label in labels], held_out_ids)
    usable, integrity = _check_predictions(predictions, input_ids)
    held_out = set(held_out_ids)
    held_out_labels = [label for label in labels if label["id"] in held_out]
    return {"integrity": integrity, "metrics": _score(usable, held_out_labels)}


def _check_configuration(
    input_ids: Collection[str], label_ids: Collection[str], held_out_ids: Collection[str]
) -> None:
    """Raise ValueError for inconsistencies that would silently change denominators."""
    inputs, labelled = set(input_ids), set(label_ids)
    problems = {
        "Duplicate input IDs": repeated_ids(input_ids),
        "Duplicate reference label IDs": repeated_ids(label_ids),
        "Duplicate held-out IDs": repeated_ids(held_out_ids),
        "Reference label IDs not in input IDs": [i for i in label_ids if i not in inputs],
        "Held-out IDs not in input IDs": [i for i in held_out_ids if i not in inputs],
        "Held-out IDs without reference labels": [i for i in held_out_ids if i not in labelled],
    }
    messages = [f"{problem}: {', '.join(ids)}" for problem, ids in problems.items() if ids]
    if messages:
        raise ValueError("; ".join(messages))


def _check_predictions(
    predictions: Sequence[Any], input_ids: Sequence[str]
) -> tuple[dict[str, Prediction], dict[str, list[str]]]:
    """Return the predictions eligible for credit and the IDs affected by each problem."""
    id_counts: Counter[str] = Counter()
    valid: dict[str, Prediction] = {}
    invalid: list[str] = []

    for position, raw in enumerate(predictions):
        raw_id = raw.get("id") if isinstance(raw, Mapping) else None
        if not is_usable_id(raw_id):
            invalid.append(f"<no valid id at position {position}>")
            continue
        id_counts[raw_id] += 1
        try:
            valid[raw_id] = Prediction.model_validate(raw)
        except ValidationError:
            invalid.append(raw_id)

    expected_ids = set(input_ids)
    integrity = {
        "missing": [email_id for email_id in input_ids if email_id not in id_counts],
        "extra": [email_id for email_id in id_counts if email_id not in expected_ids],
        "repeated": [email_id for email_id, count in id_counts.items() if count > 1],
        "invalid": list(dict.fromkeys(invalid)),
    }
    # A repeated ID is ambiguous, so none of its predictions earn credit.
    usable = {email_id: item for email_id, item in valid.items() if id_counts[email_id] == 1}
    return usable, integrity


def _score(
    predictions: Mapping[str, Prediction], labels: Sequence[Mapping[str, Any]]
) -> dict[str, dict[str, Any]]:
    # Unusable predictions become None: they stay in label-based denominators
    # but not in precision denominators, which count usable predictions only.
    pairs = [(label, predictions.get(label["id"])) for label in labels]
    outcomes = [
        (label["disposition"], prediction.disposition if prediction else None)
        for label, prediction in pairs
    ]
    task_pairs = [(label, item) for label, item in pairs if label["disposition"] == "tasks"]
    exact_matches = sum(
        item is not None
        and item.disposition == "tasks"
        and set(item.categories) == set(label["categories"])
        for label, item in task_pairs
    )
    routed_as_tasks = outcomes.count(("tasks", "tasks"))
    referred = outcomes.count(("tasks", "human_review"))
    task_total = len(task_pairs)

    metrics = {
        "routing_accuracy": _metric(
            sum(actual == predicted for actual, predicted in outcomes), len(outcomes)
        ),
        "exact_task_match": _metric(exact_matches, task_total),
        "missed_work": _metric(task_total - routed_as_tasks, task_total),
        "review_referrals": _metric(referred, task_total),
    }
    for disposition in ("duplicate", "human_review"):
        correct = outcomes.count((disposition, disposition))
        predicted_total = sum(predicted == disposition for _, predicted in outcomes)
        actual_total = sum(actual == disposition for actual, _ in outcomes)
        metrics[f"{disposition}_precision"] = _metric(correct, predicted_total)
        metrics[f"{disposition}_recall"] = _metric(correct, actual_total)
    return metrics


def _metric(count: int, denominator: int) -> dict[str, Any]:
    percentage = 100 * count / denominator if denominator else "N/A"
    return {"count": count, "denominator": denominator, "percentage": percentage}


def _load_labels(path: Path) -> list[dict[str, Any]]:
    labels = read_records(path)
    for label in labels:
        try:
            ReferenceLabel.model_validate(label)
        except ValidationError:
            # Only the ID is given, so that reference answers are never displayed.
            raise ValueError(f"Invalid reference label: {label['id']}") from None
    return labels


def _load_failures(
    path: Path, input_ids: Collection[str], predictions: Sequence[Any]
) -> list[dict[str, Any]]:
    failures = read_records(path)
    for position, failure in enumerate(failures):
        if not isinstance(failure.get("error"), str):
            raise ValueError(f"{path} has no error message at position {position}")
    failed_ids = {failure["id"] for failure in failures}
    unknown = sorted(failed_ids - set(input_ids))
    if unknown:
        raise ValueError(f"Failure IDs not in input IDs: {', '.join(unknown)}")
    # An ID in both files suggests that they come from different runs.
    predicted_ids = {
        item["id"]
        for item in predictions
        if isinstance(item, Mapping) and is_usable_id(item.get("id"))
    }
    contradictory = sorted(failed_ids & predicted_ids)
    if contradictory:
        raise ValueError(f"IDs with both a prediction and a failure: {', '.join(contradictory)}")
    return failures


def _create_report(options: argparse.Namespace) -> dict[str, Any]:
    partition_key, default_labels = MODES[options.mode]
    predictions = read_array(options.predictions)
    input_ids = [email["id"] for email in read_records(options.emails)]
    scored_ids = read_partition(options.manifest, partition_key, input_ids)
    labels = _load_labels(options.labels or default_labels)
    failures = (
        _load_failures(options.failures, input_ids, predictions) if options.failures else None
    )
    results = evaluate(predictions, labels, input_ids, scored_ids)
    missing = set(results["integrity"]["missing"])
    return {
        "mode": options.mode,
        **results,
        "missing_in_scored_partition": [i for i in scored_ids if i in missing],
        "processing_failures": failures,
    }


def _print_summary(report: Mapping[str, Any]) -> None:
    print(f"Mode: {report['mode']}")
    for name, metric in report["metrics"].items():
        percentage = metric["percentage"]
        shown = percentage if percentage == "N/A" else f"{percentage:.1f}%"
        label = name.replace("_", " ").capitalize()
        print(f"{label:<24}{metric['count']}/{metric['denominator']}  {shown}")
    counts = ", ".join(f"{name} {len(ids)}" for name, ids in report["integrity"].items())
    in_partition = len(report["missing_in_scored_partition"])
    print(f"Predictions: {counts} ({in_partition} missing in the scored partition)")
    failures = report["processing_failures"]
    if failures is None:
        print("Processing failures: not supplied")
    else:
        print(f"Processing failures: {len(failures)}")
        for failure in failures:
            print(f"  {failure['id']}: {failure['error']}")


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=tuple(MODES), default="development")
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument(
        "--report", type=Path, required=True, help="such as outputs/baseline/evaluation.json"
    )
    parser.add_argument("--failures", type=Path, help="failures.json from the same run")
    parser.add_argument("--labels", type=Path, help="defaults to the label file for the mode")
    parser.add_argument("--emails", type=Path, default=Path("data/emails.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/split_manifest.json"))
    options = parser.parse_args(arguments)

    try:
        report = _create_report(options)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Evaluation not completed: {error}") from None
    write_json(options.report, report)
    _print_summary(report)


if __name__ == "__main__":
    main()
