import httpx
import pytest

from conftest import ADMIN_KEY
from parking_bot.approval import ChannelError
from parking_bot.approval.infrastructure import RestAdminChannel


def test_send_and_fetch(channel):
    sent = channel.send(7, "Please review", {"car_number": "AA1234BB"})

    fetched = channel.fetch(sent.id)

    assert fetched.reservation_id == 7
    assert fetched.status == "pending"
    assert fetched.details == {"car_number": "AA1234BB"}


def test_administrator_decision_is_visible_to_the_agent(channel):
    sent = channel.send(7, "Please review", {})

    channel.decide(sent.id, "approved", "Welcome")

    fetched = channel.fetch(sent.id)
    assert (fetched.status, fetched.comment, fetched.decided_by) == (
        "approved",
        "Welcome",
        "administrator",
    )


def test_agent_resolution_is_marked_as_made_by_the_agent(channel):
    sent = channel.send(7, "Please review", {})
    channel.reply(sent.id, "no way")

    resolved = channel.resolve(sent.id, "refused", "Not possible")

    assert (resolved.status, resolved.decided_by) == ("refused", "agent")


def test_clarification_and_listing(channel):
    sent = channel.send(7, "Please review", {})
    channel.send(8, "Another one", {})

    channel.reply(sent.id, "hm?")
    channel.ask_clarification(sent.id, "Approve or refuse?", "hm?")

    assert [r.reservation_id for r in channel.list_requests("pending")] == [7, 8]
    assert channel.fetch(sent.id).agent_note == "Approve or refuse?"
    assert channel.list_requests("approved") == []


def test_wrong_key_is_reported_as_channel_error(admin_client):
    channel = RestAdminChannel("http://testserver", "wrong", client=admin_client)

    with pytest.raises(ChannelError, match="401"):
        channel.send(7, "Please review", {})


def test_second_decision_is_reported_as_channel_error(channel):
    sent = channel.send(7, "Please review", {})
    channel.decide(sent.id, "approved")

    with pytest.raises(ChannelError, match="409"):
        channel.decide(sent.id, "refused")


def test_unreachable_service_is_reported_as_channel_error():
    def refuse(request):
        raise httpx.ConnectError("connection refused")

    client = httpx.Client(base_url="http://admin.invalid", transport=httpx.MockTransport(refuse))
    channel = RestAdminChannel("http://admin.invalid", ADMIN_KEY, client=client)

    with pytest.raises(ChannelError, match="not reachable"):
        channel.fetch(1)


def test_clarification_does_not_hide_a_newer_reply(channel):
    sent = channel.send(7, "Please review", {})
    channel.reply(sent.id, "hm?")
    channel.reply(sent.id, "never mind, approve it")

    channel.ask_clarification(sent.id, "Approve or refuse?", "hm?")

    assert channel.fetch(sent.id).status == "replied"


def test_garbage_from_the_service_is_a_channel_error():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="<html>proxy</html>"))
    client = httpx.Client(base_url="http://admin", transport=transport)
    with pytest.raises(ChannelError):
        RestAdminChannel("http://admin", ADMIN_KEY, client=client).fetch(1)


def test_error_text_is_readable(channel):
    sent = channel.send(7, "Please review", {})
    channel.decide(sent.id, "approved")

    with pytest.raises(ChannelError, match="409: The request already has a final decision"):
        channel.decide(sent.id, "refused")
    with pytest.raises(ChannelError, match="422: .*greater than 0"):
        channel.fetch(0)
