from datetime import datetime

import pytest

from parking_bot.reservation.validation import (
    FieldError,
    normalise_car_number,
    normalise_name,
    parse_datetime,
    validate_period,
)

NOW = datetime(2030, 5, 1, 12, 0)  # Wednesday


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("olena", "Olena"),
        ("  Anna-Maria ", "Anna-Maria"),
        ("O'Brien", "O'Brien"),
        ("Ґанна", "Ґанна"),
    ],
)
def test_normalise_name_accepts_real_names(raw, expected):
    assert normalise_name(raw) == expected


@pytest.mark.parametrize("raw", ["A", "R2D2", "Bob; DROP TABLE", "x" * 51, "-"])
def test_normalise_name_rejects_garbage(raw):
    with pytest.raises(FieldError):
        normalise_name(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("aa 1234 bb", "AA1234BB"), ("KA-5678-HH", "KA5678HH"), ("АА1234ВВ", "АА1234ВВ")],
)
def test_normalise_car_number(raw, expected):
    assert normalise_car_number(raw) == expected


@pytest.mark.parametrize("raw", ["123", "ABCDEFGH", "12345678", "AA1234BB!!", "A" * 11 + "1"])
def test_normalise_car_number_rejects_invalid(raw):
    with pytest.raises(FieldError):
        normalise_car_number(raw)


def test_parse_datetime_drops_timezone_and_seconds():
    assert parse_datetime("2030-05-06T10:15:42+03:00") == datetime(2030, 5, 6, 10, 15)
    with pytest.raises(FieldError):
        parse_datetime("next monday")


def test_parse_datetime_needs_a_time():
    with pytest.raises(FieldError, match="time as well"):
        parse_datetime("2030-05-06")


def test_valid_period_passes(repo):
    validate_period(
        datetime(2030, 5, 6, 10, 0),
        datetime(2030, 5, 8, 18, 0),
        now=NOW,
        hours_for=repo.get_hours_for,
    )


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        (datetime(2030, 4, 30, 10, 0), datetime(2030, 5, 6, 10, 0), "future"),
        (datetime(2030, 5, 6, 10, 0), datetime(2030, 5, 6, 9, 0), "after its start"),
        (datetime(2030, 5, 6, 10, 0), datetime(2030, 5, 6, 10, 10), "30 minutes"),
        (datetime(2030, 5, 6, 10, 0), datetime(2030, 6, 20, 10, 0), "30 days"),
        (datetime(2030, 5, 6, 5, 0), datetime(2030, 5, 6, 10, 0), "arrival time"),
        (datetime(2030, 5, 6, 10, 0), datetime(2030, 5, 11, 23, 0), "departure time"),
        (datetime(2031, 1, 8, 10, 0), datetime(2031, 1, 8, 18, 0), "90 days in advance"),
    ],
)
def test_invalid_periods_are_rejected(repo, start, end, message):
    with pytest.raises(FieldError, match=message):
        validate_period(start, end, now=NOW, hours_for=repo.get_hours_for)
