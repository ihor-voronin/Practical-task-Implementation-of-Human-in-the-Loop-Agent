from datetime import datetime

import pytest

from parking_bot.approval.domain import AlreadyDecidedError, ApprovalRequest

AT = datetime(2030, 5, 1, 12, 30)


@pytest.fixture
def request_():
    return ApprovalRequest(id=1, reservation_id=7, message="Please review", created_at=AT)


def test_new_request_is_pending_and_open(request_):
    assert request_.status == "pending"
    assert not request_.final


def test_reply_marks_the_request_for_the_agent(request_):
    request_.ask_clarification("Approve or refuse?")

    request_.reply("  fine by me  ")

    assert request_.status == "replied"
    assert request_.admin_reply == "fine by me"
    assert request_.agent_note is None


def test_empty_reply_is_rejected(request_):
    with pytest.raises(ValueError):
        request_.reply("   ")

    assert request_.status == "pending"


def test_clarification_puts_the_request_back_in_the_queue(request_):
    request_.reply("hm?")

    request_.ask_clarification("Approve or refuse?")

    assert request_.status == "pending"
    assert request_.agent_note == "Approve or refuse?"


@pytest.mark.parametrize("decision", ["approved", "refused"])
def test_decision_is_final(request_, decision):
    request_.decide(decision, " ok ", "administrator", AT)

    assert request_.final and request_.status == decision
    assert request_.comment == "ok"
    assert request_.decided_by == "administrator"
    assert request_.decided_at == AT


def test_decided_request_cannot_be_changed(request_):
    request_.decide("refused", "", "administrator", AT)

    with pytest.raises(AlreadyDecidedError):
        request_.decide("approved", "", "administrator", AT)
    with pytest.raises(AlreadyDecidedError):
        request_.reply("changed my mind")
    with pytest.raises(AlreadyDecidedError):
        request_.ask_clarification("sure?")
    assert request_.status == "refused"
