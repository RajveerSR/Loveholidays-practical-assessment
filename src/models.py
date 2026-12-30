"""Validated data structures shared by prediction and evaluation."""

from typing import ClassVar, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Disposition = Literal["tasks", "no_action", "duplicate", "human_review"]
Category = Literal["contracts", "contract_queries", "stop_sales", "special_offers"]


def is_usable_id(value: object) -> bool:
    """Return whether a value can identify an email."""
    return isinstance(value, str) and bool(value.strip())


class Prediction(BaseModel):
    """A routing decision that satisfies the schema and the stricter rules in the spec."""

    dispositions_with_categories: ClassVar[frozenset[str]] = frozenset({"tasks"})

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
        if self.disposition == "tasks" and not self.categories:
            raise ValueError("tasks require at least one category")
        if self.categories and self.disposition not in self.dispositions_with_categories:
            raise ValueError(f"{self.disposition} must not have categories")
        return self


class ReferenceLabel(Prediction):
    """A reference answer. Reviews may list provisional categories, which are not scored."""

    dispositions_with_categories = frozenset({"tasks", "human_review"})


class Attachment(BaseModel):
    filename: str
    text: str


class Email(BaseModel):
    """The input fields that duplicate detection and classification rely on."""

    id: str
    subject: str
    sender: str = Field(alias="from")
    to: str
    cc: str
    date: str
    body: str
    attachments: list[Attachment]
