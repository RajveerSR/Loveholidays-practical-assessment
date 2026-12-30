"""Offline, deterministic scoring of saved predictions."""

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from src.models import Prediction, is_usable_id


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
        "Duplicate input IDs": _repeated(input_ids),
        "Duplicate reference label IDs": _repeated(label_ids),
        "Duplicate held-out IDs": _repeated(held_out_ids),
        "Reference label IDs not in input IDs": [i for i in label_ids if i not in inputs],
        "Held-out IDs not in input IDs": [i for i in held_out_ids if i not in inputs],
        "Held-out IDs without reference labels": [i for i in held_out_ids if i not in labelled],
    }
    messages = [f"{problem}: {', '.join(ids)}" for problem, ids in problems.items() if ids]
    if messages:
        raise ValueError("; ".join(messages))


def _repeated(ids: Iterable[str]) -> list[str]:
    return [email_id for email_id, count in Counter(ids).items() if count > 1]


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
