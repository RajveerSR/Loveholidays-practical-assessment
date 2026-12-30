"""Deterministic, content-based duplicate detection."""

import re
from collections.abc import Iterable, Mapping
from email.utils import parseaddr
from typing import Any

# Only a URL directly after explicit subscription wording, on the same line, is ignored.
# Any other URL may identify different work, such as an amended contract.
SUBSCRIPTION_LINK = re.compile(
    r"\b((?:update|manage) your (?:email |subscription )?preferences"
    r"|unsubscribe(?: from this list| here)?)"
    r"([ \t.:]*[(<]?)https?://[^\s<>()]+",
    re.IGNORECASE,
)

ContentKey = tuple[str, str, tuple[str, ...]]


def find_duplicates(emails: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Map each duplicate ID to the ID of the first arrival with the same content."""
    first_arrivals: dict[ContentKey, str] = {}
    duplicates: dict[str, str] = {}

    for email in emails:
        original_id = first_arrivals.setdefault(_content_key(email), email["id"])
        if original_id != email["id"]:
            duplicates[email["id"]] = original_id

    return duplicates


def _content_key(email: Mapping[str, Any]) -> ContentKey:
    # Subjects and Message-IDs are excluded because neither establishes a duplicate.
    return (
        _sender_address(email["from"]),
        _normalise(email["body"]),
        tuple(_normalise(attachment["text"]) for attachment in email["attachments"]),
    )


def _sender_address(sender: str) -> str:
    # Fall back to the raw value so that unparseable senders do not all match.
    return (parseaddr(sender)[1] or sender).strip().lower()


def _normalise(text: str) -> str:
    # Links are replaced first because the pattern relies on line breaks.
    without_links = SUBSCRIPTION_LINK.sub(r"\1\2[link]", text)
    return " ".join(without_links.split())
