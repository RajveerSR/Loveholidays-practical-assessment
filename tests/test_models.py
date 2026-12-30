import pytest
from pydantic import ValidationError

from src.models import Prediction, ReferenceLabel


def prediction_data(**changes):
    return {"id": "a", "disposition": "tasks", "categories": ["contracts"]} | changes


@pytest.mark.parametrize(
    ("disposition", "categories"),
    [
        pytest.param("tasks", ["contracts"], id="single-category-task"),
        pytest.param("tasks", ["stop_sales", "special_offers"], id="multi-category-task"),
        pytest.param("no_action", [], id="no-action"),
        pytest.param("duplicate", [], id="duplicate"),
        pytest.param("human_review", [], id="human-review"),
    ],
)
def test_valid_predictions_are_accepted(disposition, categories):
    data = prediction_data(disposition=disposition, categories=categories)

    assert Prediction.model_validate(data).model_dump() == data


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"disposition": "unknown"}, id="unknown-disposition"),
        pytest.param({"categories": ["unknown"]}, id="unknown-category"),
        pytest.param({"categories": []}, id="task-without-categories"),
        pytest.param({"categories": ["contracts", "contracts"]}, id="repeated-category"),
        pytest.param({"disposition": "no_action"}, id="categories-on-no-action"),
        pytest.param({"disposition": "duplicate"}, id="categories-on-duplicate"),
        pytest.param({"disposition": "human_review"}, id="categories-on-human-review"),
        pytest.param({"id": ""}, id="empty-id"),
        pytest.param({"id": " \t\n"}, id="whitespace-id"),
    ],
)
def test_invalid_predictions_are_rejected(changes):
    with pytest.raises(ValidationError):
        Prediction.model_validate(prediction_data(**changes))


@pytest.mark.parametrize("field", ["id", "disposition", "categories"])
def test_required_fields_cannot_be_omitted(field):
    data = prediction_data()
    del data[field]

    with pytest.raises(ValidationError):
        Prediction.model_validate(data)


@pytest.mark.parametrize("categories", [[], ["contracts"]], ids=["none", "provisional"])
def test_human_review_labels_may_have_provisional_categories(categories):
    label = ReferenceLabel(id="a", disposition="human_review", categories=categories)

    assert label.categories == categories


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"disposition": "taks"}, id="unknown-disposition"),
        pytest.param({"categories": []}, id="task-without-categories"),
        pytest.param({"disposition": "no_action"}, id="categories-on-no-action"),
        pytest.param({"disposition": "duplicate"}, id="categories-on-duplicate"),
    ],
)
def test_invalid_labels_are_rejected(changes):
    with pytest.raises(ValidationError):
        ReferenceLabel.model_validate(prediction_data(**changes))
