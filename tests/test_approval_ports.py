from datetime import datetime

import pytest

from conftest import NOW, ScriptedChatModel
from parking_bot.approval import AdminAgent, ApprovalRequest, ChannelError
from parking_bot.approval.application.ports import RequestGoneError


class FakeChannel:
    """Keeps requests in a dict, no HTTP."""

    def __init__(self):
        self.requests = {}
        self.down = False

    def send(self, reservation_id, message, details):
        if self.down:
            raise ChannelError("down")
        request = ApprovalRequest(len(self.requests) + 1, reservation_id, message, NOW, details)
        self.requests[request.id] = request
        return request

    def fetch(self, request_id):
        if request_id not in self.requests:
            raise RequestGoneError("no such request")
        return self.requests[request_id]

    def resolve(self, request_id, decision, comment):
        self.requests[request_id].decide(decision, comment, "agent", NOW)
        return self.requests[request_id]

    def ask_clarification(self, request_id, message, about):
        self.requests[request_id].ask_clarification(message, about)
        return self.requests[request_id]


@pytest.fixture
def fake():
    return FakeChannel()


@pytest.fixture
def agent(fake, repo):
    return AdminAgent(ScriptedChatModel(responses=[]), fake, repo, lambda: NOW)


def test_agent_works_with_any_channel(agent, fake, repo, reservation):
    request_id = agent.submit(reservation)
    fake.requests[request_id].decide("approved", "ok", "administrator", datetime(2030, 1, 1))
    assert agent.sync(reservation.id).status == "confirmed"
    assert repo.get_reservation(reservation.id).admin_comment == "ok"


def test_channel_error_leaves_the_reservation_pending(agent, fake, repo, reservation):
    fake.down = True
    with pytest.raises(ChannelError):
        agent.submit(reservation)
    stored = repo.get_reservation(reservation.id)
    assert stored.status == "pending"
    assert stored.approval_request_id is None


def test_request_lost_by_the_service_is_sent_again(agent, fake, repo, reservation):
    agent.submit(reservation)
    fake.requests.clear()

    assert agent.sync(reservation.id).status == "pending"
    assert len(fake.requests) == 1
    assert repo.get_reservation(reservation.id).approval_request_id == 1
