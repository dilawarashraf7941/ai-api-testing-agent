"""Outbound HTTP client interface only."""

from typing import Protocol

from ai_api_testing_agent.domain.models.http import HttpRequest, HttpResponse


class HttpClient(Protocol):
    """Interface implemented by the safe HTTP transport in a later phase."""

    async def send(self, request: HttpRequest) -> HttpResponse:
        """Send one previously authorized request."""
        ...
