from datetime import datetime

import pytest

from parking_bot.db import DuplicateReservationError, NoSpaceAvailableError

START = datetime(2030, 5, 6, 10, 0)
END = datetime(2030, 5, 6, 18, 0)


def _book(repo, start=START, end=END, space_type="standard", car="AA1234BB"):
    return repo.create_reservation(
        first_name="Olena",
        last_name="Koval",
        car_number=car,
        start_at=start,
        end_at=end,
        space_type=space_type,
    )


def test_working_hours_cover_whole_week(repo):
    hours = repo.get_working_hours()

    assert [h.day_name for h in hours][0] == "Monday"
    assert len(hours) == 7
    assert repo.get_hours_for(5).open_time == "08:00"


def test_prices_contain_core_tariffs(repo):
    prices = {p.tariff: p for p in repo.get_prices()}

    assert prices["hourly"].amount == 40.0
    assert prices["daily"].currency == "UAH"


def test_all_spaces_free_without_reservations(repo):
    assert repo.count_available(START, END) == {"accessible": 4, "ev": 6, "standard": 50}


def test_reservation_reduces_availability_only_for_overlapping_period(repo):
    reservation = _book(repo)

    assert reservation.status == "pending"
    assert reservation.space_label.startswith("L1-S")
    assert repo.count_available(START, END)["standard"] == 49
    # starts exactly when the reservation ends -> no overlap
    assert repo.count_available(END, datetime(2030, 5, 6, 20, 0))["standard"] == 50


def test_two_reservations_get_different_spaces(repo):
    first = _book(repo)
    second = _book(repo, car="KA7777KA")

    assert first.space_label != second.space_label


def test_no_space_available_raises(repo):
    for n in range(4):
        _book(repo, space_type="accessible", car=f"AA000{n}BB")

    with pytest.raises(NoSpaceAvailableError):
        _book(repo, space_type="accessible", car="AA9999BB")
    assert repo.count_available(START, END)["accessible"] == 0


def test_get_reservation_round_trip(repo):
    created = _book(repo)
    loaded = repo.get_reservation(created.id)

    assert loaded == created
    assert repo.get_reservation(9999) is None


def test_inverted_period_is_rejected(repo):
    with pytest.raises(ValueError):
        repo.count_available(END, START)
    with pytest.raises(ValueError):
        _book(repo, start=END, end=START)


def test_same_car_cannot_be_booked_twice_for_overlapping_periods(repo):
    _book(repo)

    with pytest.raises(DuplicateReservationError):
        _book(repo, start=datetime(2030, 5, 6, 17, 0), end=datetime(2030, 5, 6, 20, 0))
    # a later, non-overlapping period is fine
    assert _book(repo, start=END, end=datetime(2030, 5, 6, 20, 0)).id == 2
