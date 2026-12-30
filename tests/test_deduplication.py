"""Expected interface: find_duplicates(emails) -> {duplicate_id: first_arrival_id}."""

import pytest

from src import deduplication

BODY = (
    "Please amend booking AB12345 to 14 May 2026.\n"
    "The new total is EUR 450.00.\n"
    "\n"
    "On 1 May 2026, Reservations wrote:\n"
    "> The current total is EUR 400.00."
)


def make_email(email_id, **changes):
    email = {
        "id": email_id,
        "subject": "Booking update",
        "from": "Hotel Example <bookings@hotel.example>",
        "to": "supply@agency.example",
        "cc": "",
        "date": "Fri, 01 May 2026 10:00:00 +0000",
        "message_id": f"<{email_id}@hotel.example>",
        "references": "",
        "in_reply_to": "",
        "body": BODY,
        "attachments": [],
    }
    return email | changes


def attachment(text, filename="document.txt"):
    return {"filename": filename, "text": text}


def test_first_arrival_is_not_a_duplicate():
    assert deduplication.find_duplicates([make_email("first")]) == {}


def test_exact_repeat_with_different_message_id_is_a_duplicate():
    emails = [
        make_email("first", message_id="<one@hotel.example>"),
        make_email("second", message_id="<two@hotel.example>"),
    ]

    assert deduplication.find_duplicates(emails) == {"second": "first"}


def test_third_copy_references_first_arrival():
    emails = [make_email("first"), make_email("second"), make_email("third")]

    assert deduplication.find_duplicates(emails) == {
        "second": "first",
        "third": "first",
    }


def test_supplied_order_determines_the_original():
    emails = [
        make_email("z-first", date="Sat, 02 May 2026 10:00:00 +0000"),
        make_email("a-second", date="Fri, 01 May 2026 10:00:00 +0000"),
    ]

    assert deduplication.find_duplicates(emails) == {"a-second": "z-first"}


def test_changed_subject_with_identical_content_is_a_duplicate():
    emails = [make_email("first"), make_email("second", subject="Reminder")]

    assert deduplication.find_duplicates(emails) == {"second": "first"}


def test_same_subject_and_message_id_do_not_establish_a_duplicate():
    emails = [
        make_email("first", message_id="<shared@hotel.example>"),
        make_email(
            "second",
            message_id="<shared@hotel.example>",
            body="Please close all double rooms.",
        ),
    ]

    assert deduplication.find_duplicates(emails) == {}


def test_identical_acknowledgements_from_different_senders_are_distinct():
    emails = [
        make_email("first", body="Confirmed, thank you."),
        make_email(
            "second",
            body="Confirmed, thank you.",
            **{"from": "Hotel Example <bookings@other.example>"},
        ),
    ]

    assert deduplication.find_duplicates(emails) == {}


@pytest.mark.parametrize(
    ("original", "changed"),
    [
        pytest.param("14 May 2026", "15 May 2026", id="date"),
        pytest.param("EUR 450.00", "EUR 455.00", id="amount"),
        pytest.param("AB12345", "AB12346", id="booking-reference"),
        pytest.param("> The current total is EUR 400.00.", "> The current total is EUR 410.00.", id="quoted-history"),
    ],
)
def test_changed_operational_content_is_distinct(original, changed):
    emails = [
        make_email("first"),
        make_email("second", body=BODY.replace(original, changed)),
    ]

    assert deduplication.find_duplicates(emails) == {}


def test_identical_attachments_are_a_duplicate():
    attachments = [attachment("Invoice INV-100: EUR 50.00")]
    emails = [
        make_email("first", attachments=attachments),
        make_email("second", attachments=attachments),
    ]

    assert deduplication.find_duplicates(emails) == {"second": "first"}


@pytest.mark.parametrize(
    ("first_attachments", "second_attachments"),
    [
        pytest.param(
            [attachment("Invoice INV-100: EUR 50.00")],
            [attachment("Invoice INV-101: EUR 50.00")],
            id="changed-text",
        ),
        pytest.param(
            [attachment("Terms", "terms.txt"), attachment("Rate: EUR 80", "rates.txt")],
            [attachment("Terms", "terms.txt"), attachment("Rate: EUR 85", "rates.txt")],
            id="one-of-several-changed",
        ),
        pytest.param([], [attachment("Invoice INV-100")], id="attachment-added"),
    ],
)
def test_changed_attachments_are_distinct(first_attachments, second_attachments):
    emails = [
        make_email("first", attachments=first_attachments),
        make_email("second", attachments=second_attachments),
    ]

    assert deduplication.find_duplicates(emails) == {}


def test_whitespace_and_line_endings_are_normalised():
    emails = [
        make_email(
            "first",
            body="Close room A.\nReopen room B.",
            attachments=[attachment("Date: 14 May\nRoom: A")],
        ),
        make_email(
            "second",
            body="  Close  room A.\r\n\r\nReopen\troom B.\r\n",
            attachments=[attachment("Date:  14 May\r\nRoom: A\r\n")],
        ),
    ]

    assert deduplication.find_duplicates(emails) == {"second": "first"}


@pytest.mark.parametrize(
    "footer",
    [
        pytest.param("You can update your preferences (https://mail.example/{token})", id="preferences"),
        pytest.param("You can unsubscribe from this list (https://mail.example/{token})", id="unsubscribe"),
    ],
)
def test_changed_subscription_links_are_ignored(footer):
    emails = [
        make_email("first", body=f"{BODY}\n{footer.format(token='aaa')}"),
        make_email("second", body=f"{BODY}\n{footer.format(token='bbb')}"),
    ]

    assert deduplication.find_duplicates(emails) == {"second": "first"}


def test_changed_operational_url_is_distinct_even_with_subscription_footer():
    body = (
        "Download the amended contract: https://hotel.example/contracts/{contract}\n"
        "You can unsubscribe from this list (https://mail.example/{token})"
    )
    emails = [
        make_email("first", body=body.format(contract="100", token="aaa")),
        make_email("second", body=body.format(contract="101", token="bbb")),
    ]

    assert deduplication.find_duplicates(emails) == {}


def test_operational_url_on_the_line_after_an_unsubscribe_notice_is_preserved():
    body = "Reply STOP to unsubscribe\nhttps://hotel.example/contracts/{contract}"
    emails = [
        make_email("first", body=body.format(contract="100")),
        make_email("second", body=body.format(contract="101")),
    ]

    assert deduplication.find_duplicates(emails) == {}
