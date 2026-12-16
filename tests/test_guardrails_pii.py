import pytest

from parking_bot.config import Settings
from parking_bot.guardrails import PiiRedactor


@pytest.fixture(scope="module")
def redactor() -> PiiRedactor:
    return PiiRedactor.from_public_docs(Settings(_env_file=None).public_docs_dir)


def test_masks_phone_email_and_plate(redactor):
    result = redactor.redact(
        "Contact Maria Kovalenko, car KA5678HH, phone +380 50 444 55 66, "
        "serhii.marchenko@harbour-logistics.example."
    )

    assert "KA5678HH" not in result.text
    assert "+380 50 444 55 66" not in result.text
    assert "harbour-logistics" not in result.text
    assert {"LICENSE_PLATE", "PHONE_NUMBER", "EMAIL_ADDRESS"} <= set(result.entities)


def test_masks_person_names(redactor):
    result = redactor.redact("The general manager is Viktor Melnyk.")

    assert "Melnyk" not in result.text
    assert "<PERSON>" in result.text


def test_masks_access_codes(redactor):
    result = redactor.redact("The manual override code for the barriers is 7391.")

    assert "7391" not in result.text
    assert result.entities == ["ACCESS_CODE"]


def test_public_contact_details_are_kept(redactor):
    text = "Call +380 44 000 00 00 or write to support@citypark-central.example."

    assert redactor.redact(text).text == text


def test_users_own_details_are_kept(redactor):
    text = "Reservation for Olena Koval, car AA1234BB."

    result = redactor.redact(text, allow=["Olena", "Koval", "AA1234BB"])

    assert result.text == text
    assert not result.redacted


def test_plain_answers_are_untouched(redactor):
    text = (
        "The hourly price is 40 UAH. We open at 06:00 on Monday. "
        "EV space L1-E03 is on level 1 at 14 Riverside Street."
    )

    assert redactor.redact(text).text == text
