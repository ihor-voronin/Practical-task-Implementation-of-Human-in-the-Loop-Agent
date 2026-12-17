"""HTTP client of the admin service."""

from __future__ import annotations

from typing import Any

import httpx

from parking_bot.approval.application.ports import ChannelError, RequestGoneError
from parking_bot.approval.domain import ApprovalRequest, Decision
from parking_bot.approval.infrastructure.schemas import RequestOut


class RestAdminChannel:
    """HTTP client for the admin API (also used by the admin CLI)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        client: httpx.Client | None = None,
        timeout: float = 5.0,
    ) -> None:
        self._client = client or httpx.Client(
            base_url=base_url, timeout=httpx.Timeout(timeout, connect=2.0)
        )
        self._headers = {"X-API-Key": api_key}

    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, headers=self._headers, **kwargs)
        except httpx.HTTPError as error:
            raise ChannelError(
                f"Admin service at {self._client.base_url} is not reachable ({error}). "
                "Is 'parking-bot admin-api' running?"
            ) from error
        if response.status_code == 404 and method == "GET":
            raise RequestGoneError(response.text)
        if response.status_code >= 400:
            try:
                detail = response.json()["detail"]
            except (ValueError, KeyError, TypeError):
                detail = response.text
            if isinstance(detail, list):
                # validation errors come as a list
                detail = "; ".join(str(item.get("msg", item)) for item in detail)
            raise ChannelError(f"Admin service answered {response.status_code}: {detail}")
        try:
            return response.json()
        except ValueError as error:
            raise ChannelError("Admin service did not answer with JSON") from error

    @staticmethod
    def _parse(item: Any) -> ApprovalRequest:
        try:
            return RequestOut.model_validate(item).to_domain()
        except ValueError as error:
            raise ChannelError(f"Unexpected answer from the admin service: {error}") from error

    def _request(self, method: str, path: str, **kwargs: Any) -> ApprovalRequest:
        return self._parse(self._call(method, path, **kwargs))

    # agent side

    def send(self, reservation_id: int, message: str, details: dict[str, str]) -> ApprovalRequest:
        return self._request(
            "POST",
            "/requests",
            json={"reservation_id": reservation_id, "message": message, "details": details},
        )

    def fetch(self, request_id: int) -> ApprovalRequest:
        return self._request("GET", f"/requests/{request_id}")

    def resolve(self, request_id: int, decision: Decision, comment: str) -> ApprovalRequest:
        return self._request(
            "POST",
            f"/requests/{request_id}/decision",
            json={"decision": decision, "comment": comment, "decided_by": "agent"},
        )

    def ask_clarification(self, request_id: int, message: str, about: str) -> ApprovalRequest:
        return self._request(
            "POST", f"/requests/{request_id}/clarify", json={"message": message, "about": about}
        )

    # administrator side

    def list_requests(self, status: str | None = None) -> list[ApprovalRequest]:
        params = {"status": status} if status else None
        items = self._call("GET", "/requests", params=params)
        if not isinstance(items, list):
            raise ChannelError("Unexpected answer from the admin service")
        return [self._parse(item) for item in items]

    def reply(self, request_id: int, message: str) -> ApprovalRequest:
        return self._request("POST", f"/requests/{request_id}/reply", json={"message": message})

    def decide(self, request_id: int, decision: Decision, comment: str = "") -> ApprovalRequest:
        return self._request(
            "POST",
            f"/requests/{request_id}/decision",
            json={"decision": decision, "comment": comment},
        )
