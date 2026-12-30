"""Classification of a single email with the OpenAI Responses API."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Literal

from openai import APIStatusError, OpenAI, OpenAIError
from openai.types.responses import Response
from pydantic import BaseModel, ConfigDict, ValidationError

from src.models import Category, Prediction
from src.prompts import BASELINE_PROMPT

DEFAULT_MODEL = "gpt-5.4-mini"
DEFAULT_REASONING_EFFORT = "low"
TIMEOUT_SECONDS = 60.0
MAX_RETRIES = 2
MAX_OUTPUT_TOKENS = 4000
EMAIL_FIELDS = ("subject", "from", "to", "cc", "date", "body", "attachments")


class Decision(BaseModel):
    # Duplicates are found deterministically, so the model is not offered that option.
    # The ID is also omitted because the pipeline assigns it.
    model_config = ConfigDict(extra="forbid")

    disposition: Literal["tasks", "human_review", "no_action"]
    categories: list[Category]


# The SDK does not validate responses, so the parts used here are checked explicitly.
class _ContentPart(BaseModel):
    type: str
    text: str | None = None


class _OutputItem(BaseModel):
    type: str
    content: list[_ContentPart] | None = None


class _ResponseOutput(BaseModel):
    output: list[_OutputItem]


@dataclass(frozen=True)
class ClassificationResult:
    """Either a prediction or a sanitised error, with details of the call."""

    prediction: Prediction | None
    error: str | None
    call: dict[str, Any]


def create_client() -> OpenAI:
    """Create a client that reads its key from the environment.

    The SDK retries timeouts, connection errors, rate limits and server errors with
    backoff, up to MAX_RETRIES times.
    """
    return OpenAI(timeout=TIMEOUT_SECONDS, max_retries=MAX_RETRIES)


def classify(
    client: OpenAI,
    email: Mapping[str, Any],
    model: str = DEFAULT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    prompt: str = BASELINE_PROMPT,
) -> ClassificationResult:
    started = perf_counter()
    response: Any = None
    prediction: Prediction | None = None
    error: str | None = None
    try:
        response = client.responses.create(
            model=model,
            reasoning={"effort": reasoning_effort},
            instructions=prompt,
            # JSON encoding keeps supplier text inside its own fields.
            input=json.dumps({name: email[name] for name in EMAIL_FIELDS}, ensure_ascii=False),
            text={
                "format": {
                    "type": "json_schema",
                    "name": "routing_decision",
                    "strict": True,
                    "schema": Decision.model_json_schema(),
                }
            },
            max_output_tokens=MAX_OUTPUT_TOKENS,
            store=False,
        )
    except OpenAIError as api_error:
        error = _describe(api_error)
    latency = perf_counter() - started

    if error is None:
        prediction, error = _read_decision(response, email["id"])
    return ClassificationResult(prediction, error, _call_details(response, model, latency))


def _read_decision(response: Any, email_id: str) -> tuple[Prediction | None, str | None]:
    if not isinstance(response, Response):
        return None, "Invalid response: not a Responses API object"
    if response.status != "completed":
        return None, f"Invalid response: status {response.status}"
    try:
        output = _ResponseOutput.model_validate(response, from_attributes=True).output
        parts = [
            part for item in output if item.type == "message" for part in item.content or []
        ]
        if any(part.type == "refusal" for part in parts):
            return None, "Invalid response: refused"
        text = "".join(part.text or "" for part in parts if part.type == "output_text")
        decision = Decision.model_validate_json(text)
    except ValidationError:
        return None, "Invalid response: does not match the schema"
    try:
        return Prediction(id=email_id, **decision.model_dump()), None
    except ValidationError:
        return None, "Invalid response: breaks the routing rules"


def _describe(error: OpenAIError) -> str:
    # API messages can repeat part of the key or the email, so only the type is kept.
    name = type(error).__name__
    return f"{name} (status {error.status_code})" if isinstance(error, APIStatusError) else name


def _call_details(response: Any, requested_model: str, latency: float) -> dict[str, Any]:
    # Rejected responses still consume tokens, so their usage is recorded too.
    usage = getattr(response, "usage", None)
    input_details = getattr(usage, "input_tokens_details", None)
    output_details = getattr(usage, "output_tokens_details", None)
    return {
        "model": getattr(response, "model", None) or requested_model,
        "latency_seconds": round(latency, 3),
        "input_tokens": _token_count(usage, "input_tokens"),
        "cached_input_tokens": _token_count(input_details, "cached_tokens"),
        "output_tokens": _token_count(usage, "output_tokens"),
        "reasoning_tokens": _token_count(output_details, "reasoning_tokens"),
    }


def _token_count(source: Any, name: str) -> int | None:
    """Return a reported count, or None when it is unavailable. Zero is a real count."""
    value = getattr(source, name, None)
    return value if isinstance(value, int) else None
