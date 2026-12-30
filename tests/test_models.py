import pytest
from pydantic import ValidationError

from src.models import Prediction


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
