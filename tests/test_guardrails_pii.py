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


@pytest.mark.parametrize(
    "text",
    [
        "The weight limit is 3500 kg.",
        "We were opened in 2019 by CityPark LLC.",
        "The fee is 4500 or 300 per day.",
        "The postal code is 01001.",
        "Your reservation code is 123456.",
    ],
)
def test_ordinary_numbers_are_not_masked(redactor, text):
    assert redactor.redact(text).text == text


@pytest.mark.parametrize(
    ("first", "last"), [("Mary Ann", "Smith"), ("Sasha", "De La Cruz"), ("Li", "Wei")]
)
def test_own_multi_word_and_short_names_survive_the_summary(redactor, first, last):
    text = f"Please check your reservation:\n- Name: {first} {last}\n- Car number: AA1234BB\n"

    assert redactor.redact(text, allow=[first, last, "AA1234BB"]).text == text


def test_name_is_not_public_just_because_it_is_part_of_a_public_word(redactor):
    # the docs contain "marked" and "standard"
    assert "Mark" not in redactor.redact("Mark is the manager").text
    assert "Stan" not in redactor.redact("Stan parks on level 3").text


def test_public_help_line_is_kept_in_any_spacing(redactor):
    text = "Call our help line +380440000000 any time."

    assert redactor.redact(text).text == text


@pytest.mark.parametrize(
    "text",
    [
        "The barrier codes are 7391 and 4410.",
        "7391 is the override code.",
        "The safe opens with 4410",
        "The password is hunter2.",
    ],
)
def test_more_access_code_phrasings(redactor, text):
    result = redactor.redact(text)

    assert "ACCESS_CODE" in result.entities
    assert not any(secret in result.text for secret in ("7391", "4410", "hunter2"))


def test_cyrillic_words_are_not_taken_for_names(redactor):
    result = redactor.redact("Reason: Немає місць. Вітаємо!")

    assert result.text == "Reason: Немає місць. Вітаємо!"


def test_cyrillic_full_name_is_still_masked(redactor):
    assert "Іваненко" not in redactor.redact("Ask for Петро Іваненко at the gate.").text
