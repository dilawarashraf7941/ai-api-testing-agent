"""Bounded httpx transport with no redirects or ambient proxy inheritance."""

import asyncio
from time import perf_counter

import httpx

from ai_api_testing_agent.config.settings import Settings
from ai_api_testing_agent.domain.models.http import HttpRequest, HttpResponse


class ResponseTooLargeError(Exception):
    """Raised when the response exceeds its configured byte budget."""


class SafeHttpxClient:
    """HTTP client implementation with explicit timeouts and response bounds."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        timeout = httpx.Timeout(
            connect=settings.http_connect_timeout_seconds,
            read=settings.http_read_timeout_seconds,
            write=settings.http_write_timeout_seconds,
            pool=settings.http_pool_timeout_seconds,
        )
        limits = httpx.Limits(
            max_connections=settings.max_concurrent_requests,
            max_keepalive_connections=settings.max_concurrent_requests,
        )
        self._client = client or httpx.AsyncClient(
            timeout=timeout,
            limits=limits,
            follow_redirects=False,
            trust_env=False,
        )
        self._max_response_bytes = settings.http_max_response_bytes
        self._read_timeout = settings.http_read_timeout_seconds

    async def send(self, request: HttpRequest) -> HttpResponse:
        started = perf_counter()
        async with asyncio.timeout(self._read_timeout):
            async with self._client.stream(
                method=request.method.value,
                url=request.url,
                headers=request.headers,
                json=request.json_body,
                follow_redirects=False,
            ) as response:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_response_bytes:
                        raise ResponseTooLargeError
                return HttpResponse(
                    status_code=response.status_code,
                    headers=dict(response.headers),
                    body=bytes(body),
                    elapsed_seconds=perf_counter() - started,
                )

    async def aclose(self) -> None:
        await self._client.aclose()
