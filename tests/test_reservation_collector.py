from datetime import datetime

import pytest

from parking_bot.reservation import (
    ReservationDraft,
    ReservationExtraction,
    apply_extraction,
    is_affirmative,
    is_cancel,
    is_negative,
    next_question,
    summarise,
)

NOW = datetime(2030, 5, 1, 12, 0)


def _apply(repo, draft, **fields):
    return apply_extraction(
        draft, ReservationExtraction(**fields), now=NOW, hours_for=repo.get_hours_for
    )


def test_empty_draft_asks_for_first_name():
    draft = ReservationDraft()

    assert draft.missing() == ["first_name", "last_name", "car_number", "start_at", "end_at"]
    assert "first name" in next_question(draft)


def test_fields_are_collected_across_turns(repo):
    draft, errors = _apply(repo, ReservationDraft(), first_name="olena", last_name="koval")
    assert errors == []
    assert draft.missing() == ["car_number", "start_at", "end_at"]

    draft, errors = _apply(repo, draft, car_number="aa 1234 bb")
    assert draft.car_number == "AA1234BB"

    draft, errors = _apply(repo, draft, start_at="2030-05-06T10:00", end_at="2030-05-06T18:00")
    assert errors == []
    assert draft.complete
    assert next_question(draft) is None


def test_invalid_value_is_reported_and_not_stored(repo):
    draft, errors = _apply(repo, ReservationDraft(), first_name="Olena", car_number="???")

    assert draft.first_name == "Olena"
    assert draft.car_number is None
    assert len(errors) == 1 and "car number" in errors[0]


def test_past_start_is_dropped(repo):
    draft, errors = _apply(repo, ReservationDraft(), start_at="2030-04-01T10:00")

    assert draft.start_at is None
    assert "future" in errors[0]


def test_bad_end_keeps_previously_valid_start(repo):
    draft, _ = _apply(repo, ReservationDraft(), start_at="2030-05-06T10:00")
    draft, errors = _apply(repo, draft, end_at="2030-05-06T09:00")

    assert draft.start_at == datetime(2030, 5, 6, 10, 0)
    assert draft.end_at is None
    assert errors


def test_later_message_can_correct_a_field(repo):
    draft, _ = _apply(repo, ReservationDraft(), car_number="AA1234BB")
    draft, _ = _apply(repo, draft, car_number="KA5678HH", space_type="ev")

    assert draft.car_number == "KA5678HH"
    assert draft.space_type == "ev"


def test_summary_lists_all_details(repo):
    draft, _ = _apply(
        repo,
        ReservationDraft(),
        first_name="Olena",
        last_name="Koval",
        car_number="AA1234BB",
        start_at="2030-05-06T10:00",
        end_at="2030-05-06T18:00",
    )
    text = summarise(draft)

    assert "Olena Koval" in text and "AA1234BB" in text and "06 May 2030 10:00" in text
    assert draft.own_values() == ["Olena", "Koval", "AA1234BB"]
    with pytest.raises(ValueError):
        summarise(ReservationDraft())


@pytest.mark.parametrize(
    "message", ["yes", "Yes, please", "ok", "confirm", "так", "Yes, submit it.", "ok, go ahead!"]
)
def test_affirmative(message):
    assert is_affirmative(message) and not is_negative(message)


@pytest.mark.parametrize("message", ["no", "No.", "nope", "no thanks", "ні"])
def test_negative(message):
    assert is_negative(message) and not is_affirmative(message)


@pytest.mark.parametrize(
    "message",
    ["cancel", "ok, cancel it", "yes, cancel it please", "sure, forget it", "stop", "скасувати"],
)
def test_cancel(message):
    assert is_cancel(message) and not is_affirmative(message)


@pytest.mark.parametrize(
    "message",
    [
        "correct the last name to Kovalenko",
        "ok but change the end time to 19:00",
        "Yes, but the plate is KA5678HH",
        "right, wait - wrong date",
        "No, change the date to Tuesday",
        "no problem, go ahead",
        "stop - the plate is wrong",
    ],
)
def test_corrections_are_not_a_yes_no_or_cancel(message):
    assert not is_affirmative(message)
    assert not is_negative(message)
    assert not is_cancel(message)


def test_free_text_is_neither_yes_nor_no():
    assert not is_affirmative("my car is AA1234BB")
    assert not is_negative("my car is AA1234BB")


def test_stale_start_is_dropped_when_only_the_end_is_given(repo):
    draft = ReservationDraft(start_at=datetime(2030, 5, 1, 11, 30))

    draft, errors = _apply(repo, draft, end_at="2030-05-01T18:00")

    assert draft.start_at is None
    assert draft.end_at == datetime(2030, 5, 1, 18, 0)
    assert "future" in errors[0]


def test_moving_the_start_past_the_end_keeps_the_new_start(repo):
    draft, _ = _apply(
        repo, ReservationDraft(), start_at="2030-05-06T10:00", end_at="2030-05-06T18:00"
    )

    draft, errors = _apply(repo, draft, start_at="2030-05-06T19:00")

    assert draft.start_at == datetime(2030, 5, 6, 19, 0)
    assert draft.end_at is None
    assert errors
