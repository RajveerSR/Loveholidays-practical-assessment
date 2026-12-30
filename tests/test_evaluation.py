"""Expected interface: evaluate(predictions, labels, input_ids, held_out_ids) -> report.

The report has an "integrity" section listing affected IDs and a "metrics" section.
Each metric contains a count, a denominator and a percentage from 0 to 100 or "N/A".
"""

import pytest

from src import evaluation


def record(email_id, disposition, *categories):
    return {"id": email_id, "disposition": disposition, "categories": list(categories)}


def evaluate(predictions, labels, input_ids=None, held_out_ids=None):
    label_ids = [label["id"] for label in labels]
    return evaluation.evaluate(
        predictions=predictions,
        labels=labels,
        input_ids=label_ids if input_ids is None else input_ids,
        held_out_ids=label_ids if held_out_ids is None else held_out_ids,
    )


def assert_metric(report, name, count, denominator, percentage):
    metric = report["metrics"][name]
    assert metric["count"] == count
    assert metric["denominator"] == denominator
    if percentage == "N/A":
        assert metric["percentage"] == "N/A"
    else:
        assert metric["percentage"] == pytest.approx(percentage)


def test_routing_accuracy_uses_dispositions():
    labels = [
        record("a", "tasks", "contracts"),
        record("b", "no_action"),
        record("c", "human_review"),
        record("d", "duplicate"),
    ]
    predictions = [
        record("a", "tasks", "stop_sales"),
        record("b", "no_action"),
        record("c", "human_review"),
        record("d", "no_action"),
    ]

    report = evaluate(predictions, labels)

    assert_metric(report, "routing_accuracy", 3, 4, 75)


@pytest.mark.parametrize(
    ("predicted_categories", "count", "percentage"),
    [
        pytest.param(("stop_sales", "special_offers"), 1, 100, id="exact"),
        pytest.param(("special_offers", "stop_sales"), 1, 100, id="reordered"),
        pytest.param(("stop_sales",), 0, 0, id="missing"),
        pytest.param(("stop_sales", "special_offers", "contracts"), 0, 0, id="additional"),
    ],
)
def test_exact_task_match_requires_the_full_category_set(predicted_categories, count, percentage):
    labels = [record("a", "tasks", "stop_sales", "special_offers")]
    predictions = [record("a", "tasks", *predicted_categories)]

    report = evaluate(predictions, labels)

    assert_metric(report, "exact_task_match", count, 1, percentage)
    assert_metric(report, "routing_accuracy", 1, 1, 100)


def test_human_review_is_scored_on_disposition_only():
    labels = [record("a", "human_review", "contracts")]
    predictions = [record("a", "human_review")]

    report = evaluate(predictions, labels)

    assert_metric(report, "routing_accuracy", 1, 1, 100)
    assert_metric(report, "human_review_recall", 1, 1, 100)


@pytest.mark.parametrize("disposition", ["duplicate", "human_review"])
def test_precision_and_recall(disposition):
    labels = [
        record("a", disposition),
        record("b", disposition),
        record("c", disposition),
        record("d", "no_action"),
        record("e", "no_action"),
    ]
    predictions = [
        record("a", disposition),
        record("b", "no_action"),
        record("c", "no_action"),
        record("d", disposition),
        record("e", "no_action"),
    ]

    report = evaluate(predictions, labels)

    assert_metric(report, f"{disposition}_precision", 1, 2, 50)
    assert_metric(report, f"{disposition}_recall", 1, 3, 100 / 3)


def test_missed_work_and_review_referrals_are_reported_separately():
    labels = [record(email_id, "tasks", "contracts") for email_id in "abcde"]
    predictions = [
        record("a", "tasks", "contracts"),
        record("b", "tasks", "stop_sales"),
        record("c", "human_review"),
        record("d", "no_action"),
    ]

    report = evaluate(predictions, labels)

    assert_metric(report, "missed_work", 3, 5, 60)
    assert_metric(report, "review_referrals", 1, 5, 20)
    assert_metric(report, "exact_task_match", 1, 5, 20)


def test_missing_and_extra_predictions_are_reported():
    labels = [record("a", "no_action")]
    predictions = [record("a", "no_action"), record("x", "no_action")]

    report = evaluate(predictions, labels, input_ids=["a", "b"])

    assert report["integrity"] == {
        "missing": ["b"],
        "extra": ["x"],
        "repeated": [],
        "invalid": [],
    }


def test_repeated_prediction_is_reported_once_without_credit():
    labels = [record("a", "no_action"), record("b", "no_action")]
    predictions = [
        record("a", "no_action"),
        record("a", "no_action"),
        record("b", "no_action"),
    ]

    report = evaluate(predictions, labels)

    assert report["integrity"]["repeated"] == ["a"]
    assert report["integrity"]["missing"] == []
    assert_metric(report, "routing_accuracy", 1, 2, 50)


@pytest.mark.parametrize(
    "prediction",
    [
        pytest.param(record("a", "unknown"), id="unknown-disposition"),
        pytest.param(record("a", "tasks", "unknown"), id="unknown-category"),
        pytest.param(record("a", "tasks"), id="tasks-without-categories"),
        pytest.param(record("a", "tasks", "contracts", "contracts"), id="repeated-category"),
        pytest.param(record("a", "no_action", "contracts"), id="categories-on-non-task"),
        pytest.param({"id": "a", "disposition": "tasks"}, id="missing-field"),
    ],
)
def test_invalid_prediction_is_reported_without_credit(prediction):
    labels = [record("a", "tasks", "contracts")]

    report = evaluate([prediction], labels)

    assert report["integrity"]["invalid"] == ["a"]
    assert report["integrity"]["missing"] == []
    assert_metric(report, "routing_accuracy", 0, 1, 0)
    assert_metric(report, "exact_task_match", 0, 1, 0)
    assert_metric(report, "missed_work", 1, 1, 100)


def test_missing_predictions_remain_in_denominators():
    labels = [
        record("a", "tasks", "contracts"),
        record("b", "tasks", "contracts"),
        record("c", "duplicate"),
        record("d", "human_review"),
    ]
    predictions = [record("a", "tasks", "contracts")]

    report = evaluate(predictions, labels)

    assert report["integrity"]["missing"] == ["b", "c", "d"]
    assert_metric(report, "routing_accuracy", 1, 4, 25)
    assert_metric(report, "exact_task_match", 1, 2, 50)
    assert_metric(report, "missed_work", 1, 2, 50)
    assert_metric(report, "duplicate_recall", 0, 1, 0)
    assert_metric(report, "human_review_recall", 0, 1, 0)


def test_zero_denominators_return_not_applicable():
    report = evaluate(predictions=[], labels=[])

    for name in (
        "routing_accuracy",
        "exact_task_match",
        "missed_work",
        "review_referrals",
        "duplicate_precision",
        "duplicate_recall",
        "human_review_precision",
        "human_review_recall",
    ):
        assert_metric(report, name, 0, 0, "N/A")


def test_only_held_out_labelled_records_are_scored():
    labels = [record("held-out", "duplicate"), record("development", "duplicate")]
    predictions = [
        record("held-out", "duplicate"),
        record("development", "no_action"),
        record("unlabelled", "duplicate"),
    ]

    report = evaluate(
        predictions,
        labels,
        input_ids=["held-out", "development", "unlabelled"],
        held_out_ids=["held-out"],
    )

    assert_metric(report, "routing_accuracy", 1, 1, 100)
    assert_metric(report, "duplicate_precision", 1, 1, 100)
    assert_metric(report, "duplicate_recall", 1, 1, 100)
    assert report["integrity"]["extra"] == []


@pytest.mark.parametrize(
    "malformed",
    [
        pytest.param("not an object", id="not-an-object"),
        pytest.param(None, id="null"),
        pytest.param({"disposition": "no_action", "categories": []}, id="missing-id"),
        pytest.param({"id": ["a"], "disposition": "no_action", "categories": []}, id="non-string-id"),
    ],
)
def test_prediction_without_a_usable_id_is_reported_by_position(malformed):
    labels = [record("a", "no_action"), record("b", "no_action")]

    report = evaluate([record("a", "no_action"), malformed], labels)

    assert report["integrity"]["invalid"] == ["<no valid id at position 1>"]
    assert report["integrity"]["missing"] == ["b"]
    assert_metric(report, "routing_accuracy", 1, 2, 50)


@pytest.mark.parametrize("blank_id", ["", " \t\n"], ids=["empty", "whitespace"])
def test_prediction_with_a_blank_id_is_reported_by_position(blank_id):
    labels = [record("a", "no_action")]

    report = evaluate([record("a", "no_action"), record(blank_id, "no_action")], labels)

    assert report["integrity"] == {
        "missing": [],
        "extra": [],
        "repeated": [],
        "invalid": ["<no valid id at position 1>"],
    }
    assert_metric(report, "routing_accuracy", 1, 1, 100)


@pytest.mark.parametrize(
    ("label_ids", "input_ids", "held_out_ids", "message"),
    [
        pytest.param(["a"], ["a", "b", "b"], ["a"], "Duplicate input IDs: b", id="duplicate-input"),
        pytest.param(["a", "a"], ["a"], ["a"], "Duplicate reference label IDs: a", id="duplicate-label"),
        pytest.param(["a"], ["a"], ["a", "a"], "Duplicate held-out IDs: a", id="duplicate-held-out"),
        pytest.param(["a"], ["a", "b"], ["a", "b"], "Held-out IDs without reference labels: b", id="held-out-unlabelled"),
        pytest.param(["a"], ["a"], ["a", "x"], "Held-out IDs not in input IDs: x", id="held-out-not-in-input"),
        pytest.param(["a", "x"], ["a"], ["a"], "Reference label IDs not in input IDs: x", id="label-not-in-input"),
    ],
)
def test_invalid_evaluation_configuration_raises(label_ids, input_ids, held_out_ids, message):
    labels = [record(email_id, "no_action") for email_id in label_ids]

    with pytest.raises(ValueError, match=message):
        evaluate([record("a", "no_action")], labels, input_ids, held_out_ids)
