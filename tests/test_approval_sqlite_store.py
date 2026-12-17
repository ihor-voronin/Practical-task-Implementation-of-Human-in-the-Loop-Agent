import threading
from datetime import datetime

import pytest

from parking_bot.approval.application.ports import RequestNotFoundError
from parking_bot.approval.domain import AlreadyDecidedError
from parking_bot.approval.infrastructure import SqliteRequestRepository, connect


def test_add_stores_the_request(admin_repo):
    request, created = admin_repo.add(7, "Please review", {"car_number": "AA1234BB"})

    assert created
    assert request.status == "pending"
    assert admin_repo.get(request.id).details == {"car_number": "AA1234BB"}


def test_second_request_for_the_same_reservation_returns_the_first(admin_repo):
    first, _ = admin_repo.add(7, "Please review", {})

    again, created = admin_repo.add(7, "Please review, again", {})

    assert not created
    assert again.id == first.id and again.message == "Please review"
    assert len(admin_repo.list()) == 1


def test_request_left_from_an_old_database_is_replaced(admin_repo):
    booking = {"customer": "Olena Koval", "car_number": "AA1234BB", "period": "p"}
    other, _ = admin_repo.add(7, "old", {**booking, "car_number": "KA7777KA"})
    fresh, created = admin_repo.add(7, "new", booking)
    assert created and fresh.id != other.id


def test_decided_request_is_kept_when_the_same_booking_is_sent_again(admin_repo):
    # the bot lost the answer to its first POST and the admin decided meanwhile
    booking = {"customer": "Olena Koval", "car_number": "AA1234BB", "booked_at": "2030-05-01T12:00"}
    first, _ = admin_repo.add(7, "first", booking)
    admin_repo.update(first.id, lambda r: r.decide("approved", "", "administrator", datetime.now()))

    again, created = admin_repo.add(7, "again", booking)

    assert not created
    assert (again.id, again.status) == (first.id, "approved")


def test_get_unknown_request_raises(admin_repo):
    with pytest.raises(RequestNotFoundError):
        admin_repo.get(99)


def test_list_filters_by_status(admin_repo):
    first, _ = admin_repo.add(1, "one", {})
    admin_repo.add(2, "two", {})
    admin_repo.update(first.id, lambda r: r.decide("approved", "", "administrator", datetime.now()))

    assert [r.reservation_id for r in admin_repo.list("pending")] == [2]
    assert [r.reservation_id for r in admin_repo.list("approved")] == [1]
    assert len(admin_repo.list()) == 2


def test_update_saves_what_the_domain_changed(admin_repo):
    request, _ = admin_repo.add(7, "Please review", {})
    at = datetime(2030, 5, 1, 12, 0)

    admin_repo.update(request.id, lambda r: r.decide("refused", "Level closed", "agent", at))

    stored = admin_repo.get(request.id)
    assert (stored.status, stored.comment, stored.decided_by) == (
        "refused",
        "Level closed",
        "agent",
    )
    assert stored.decided_at == at


def test_failed_change_leaves_the_request_untouched(admin_repo):
    request, _ = admin_repo.add(7, "Please review", {})
    admin_repo.update(
        request.id, lambda r: r.decide("approved", "", "administrator", datetime.now())
    )

    with pytest.raises(AlreadyDecidedError):
        admin_repo.update(request.id, lambda r: r.reply("actually no"))

    assert admin_repo.get(request.id).status == "approved"


def test_requests_survive_a_restart(tmp_path):
    path = tmp_path / "nested" / "admin.db"
    first = connect(path)
    SqliteRequestRepository(first).add(7, "Please review", {})
    first.close()

    second = connect(path)
    assert [r.reservation_id for r in SqliteRequestRepository(second).list()] == [7]
    second.close()


def test_only_one_of_two_competing_decisions_wins(admin_repo):
    request, _ = admin_repo.add(7, "Please review", {})
    results = []

    def decide(decision):
        try:
            admin_repo.update(
                request.id, lambda r: r.decide(decision, "", "administrator", datetime.now())
            )
            results.append(decision)
        except AlreadyDecidedError:
            results.append("rejected")

    threads = [threading.Thread(target=decide, args=(d,)) for d in ("approved", "refused")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results.count("rejected") == 1
    winner = next(r for r in results if r != "rejected")
    assert admin_repo.get(request.id).status == winner
