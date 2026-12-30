"""Validated data structures shared by prediction and evaluation."""

from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

Disposition = Literal["tasks", "no_action", "duplicate", "human_review"]
Category = Literal["contracts", "contract_queries", "stop_sales", "special_offers"]


def is_usable_id(value: object) -> bool:
    """Return whether a value can identify an email."""
    return isinstance(value, str) and bool(value.strip())


class Prediction(BaseModel):
    """A routing decision that satisfies the schema and the stricter rules in the spec."""

    id: str
    disposition: Disposition
    categories: list[Category]

    @field_validator("id")
    @classmethod
    def check_id(cls, value: str) -> str:
        if not is_usable_id(value):
            raise ValueError("id must not be blank")
        return value

    @model_validator(mode="after")
    def check_categories(self) -> "Prediction":
        if len(set(self.categories)) != len(self.categories):
            raise ValueError("categories must not repeat")
        if (self.disposition == "tasks") != bool(self.categories):
            raise ValueError("categories are required for tasks and must otherwise be empty")
        return self
