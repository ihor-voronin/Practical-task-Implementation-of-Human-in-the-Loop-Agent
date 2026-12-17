from datetime import datetime

import pytest
from pydantic import ValidationError

from parking_bot.approval.domain import ApprovalRequest
from parking_bot.approval.infrastructure.schemas import (
    DecisionIn,
    NewRequestIn,
    ReplyIn,
    RequestOut,
)


def test_request_round_trips_between_domain_and_json():
    request = ApprovalRequest(
        id=3,
        reservation_id=7,
        message="Please review",
        created_at=datetime(2030, 5, 1, 12, 0),
        details={"car_number": "AA1234BB"},
    )

    restored = RequestOut.model_validate_json(
        RequestOut.from_domain(request).model_dump_json()
    ).to_domain()

    assert restored == request


def test_new_request_needs_a_reservation_and_a_message():
    with pytest.raises(ValidationError):
        NewRequestIn(reservation_id=0, message="x")
    with pytest.raises(ValidationError):
        NewRequestIn(reservation_id=1, message="")


def test_decision_accepts_only_approved_or_refused():
    assert DecisionIn(decision="approved").decided_by == "administrator"
    with pytest.raises(ValidationError):
        DecisionIn(decision="maybe")


def test_reply_length_is_limited():
    with pytest.raises(ValidationError):
        ReplyIn(message="x" * 2001)
