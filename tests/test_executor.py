"""Tests for bounded transport execution and policy enforcement."""

import asyncio
from typing import Any

import httpx
import pytest
from tests.fixtures.local_api import fixture_app

from ai_api_testing_agent.config.settings import Settings
from ai_api_testing_agent.domain.models.execution import ExecutionStatus
from ai_api_testing_agent.domain.models.http import HttpMethod, HttpRequest, HttpResponse
from ai_api_testing_agent.domain.models.testing import ApiTestCase
from ai_api_testing_agent.domain.policies.execution_policy import ExecutionPolicy
from ai_api_testing_agent.integrations.http.base import HttpClient
from ai_api_testing_agent.integrations.http.client import SafeHttpxClient
from ai_api_testing_agent.integrations.http.url_validator import (
    SafeUrlBuilder,
    UrlSecurityPolicy,
)
from ai_api_testing_agent.services.test_executor import TestExecutor as ExecutorService


class FixtureResolver:
    async def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        return ("127.0.0.1",)


class CapturingClient:
    def __init__(self, response: HttpResponse | Exception | None = None) -> None:
        self.response = response or HttpResponse(
            status_code=200,
            headers={},
            body=b"ok",
            elapsed_seconds=0.001,
        )
        self.requests: list[HttpRequest] = []
        self.active = 0
        self.max_active = 0

    async def send(self, request: HttpRequest) -> HttpResponse:
        self.requests.append(request)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0.01)
            if isinstance(self.response, Exception):
                raise self.response
            return self.response
        finally:
            self.active -= 1


def _settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "app_env": "test",
        "allow_private_networks": True,
        "allowed_target_hosts": "fixture.test",
        "http_read_timeout_seconds": 1,
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)


def _case(
    method: HttpMethod = HttpMethod.GET,
    path: str = "/pets",
    **updates: object,
) -> ApiTestCase:
    values: dict[str, object] = {
        "id": f"case-{method.value.lower()}",
        "name": f"Execute {method.value}",
        "operation_reference": f"{method.value} {path}",
        "operation_id": "fixtureOperation",
        "method": method,
        "relative_path": path,
        "expected_status_codes": frozenset({200}),
        "rationale": "Exercises the controlled fixture.",
    }
    values.update(updates)
    return ApiTestCase.model_validate(values)


def _executor(
    client: HttpClient,
    settings: Settings | None = None,
    policy: ExecutionPolicy | None = None,
) -> ExecutorService:
    configured = settings or _settings()
    builder = SafeUrlBuilder(
        FixtureResolver(),
        UrlSecurityPolicy(
            app_env=configured.app_env,
            allow_private_networks=configured.allow_private_networks,
            allowed_target_hosts=configured.allowed_target_host_set,
        ),
    )
    return ExecutorService(
        client=client,
        url_builder=builder,
        policy=policy or ExecutionPolicy(),
        settings=configured,
    )


async def _fixture_client(settings: Settings) -> SafeHttpxClient:
    transport = httpx.ASGITransport(app=fixture_app, raise_app_exceptions=False)
    raw_client = httpx.AsyncClient(
        transport=transport,
        follow_redirects=False,
        trust_env=False,
    )
    return SafeHttpxClient(settings, client=raw_client)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "expected_status"),
    [(HttpMethod.GET, 200), (HttpMethod.HEAD, 200), (HttpMethod.OPTIONS, 204)],
)
async def test_safe_methods_execute_against_local_fixture(
    method: HttpMethod, expected_status: int
) -> None:
    settings = _settings()
    client = await _fixture_client(settings)
    try:
        result = await _executor(client, settings).execute("http://fixture.test", (_case(method),))
    finally:
        await client.aclose()

    assert result.results[0].status is ExecutionStatus.PASSED_EXECUTION
    assert result.results[0].status_code == expected_status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method",
    [
        HttpMethod.POST,
        HttpMethod.PUT,
        HttpMethod.PATCH,
        HttpMethod.DELETE,
        HttpMethod.TRACE,
        HttpMethod.CONNECT,
    ],
)
async def test_disallowed_methods_are_blocked_before_transport(method: HttpMethod) -> None:
    client = CapturingClient()
    result = await _executor(client).execute("http://fixture.test", (_case(method),))
    assert result.results[0].status is ExecutionStatus.BLOCKED
    assert result.results[0].classification == "forbidden_http_method"
    assert client.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "attacker.test"},
        {"Authorization": "Bearer invented"},
        {"Content-Length": "1"},
        {"Connection": "close"},
        {"Transfer-Encoding": "chunked"},
        {"X-Test": "safe\r\nInjected: yes"},
    ],
)
async def test_untrusted_headers_are_rejected(headers: dict[str, str]) -> None:
    client = CapturingClient()
    result = await _executor(client).execute("http://fixture.test", (_case(headers=headers),))
    assert result.results[0].status is ExecutionStatus.BLOCKED
    assert client.requests == []


@pytest.mark.asyncio
async def test_server_configured_authorization_is_not_returned() -> None:
    secret = "Bearer server-secret"
    settings = _settings(target_api_authorization=secret)
    client = CapturingClient(
        HttpResponse(
            status_code=200,
            headers={"Set-Cookie": "secret-cookie", "X-Visible": "safe"},
            body=b"ok",
            elapsed_seconds=0.001,
        )
    )
    response = await _executor(client, settings).execute("http://fixture.test", (_case(),))
    assert client.requests[0].headers["Authorization"] == secret
    serialized = response.model_dump_json()
    assert secret not in serialized
    assert "secret-cookie" not in serialized
    assert response.results[0].response_headers == {"X-Visible": "safe"}


@pytest.mark.asyncio
async def test_request_count_limit_blocks_excess_without_sending() -> None:
    settings = _settings(max_requests_per_run=1)
    client = CapturingClient()
    cases = (_case(), _case().model_copy(update={"id": "case-2"}))
    response = await _executor(client, settings).execute("http://fixture.test", cases)
    assert len(client.requests) == 1
    assert response.results[1].classification == "request_limit_exceeded"


@pytest.mark.asyncio
async def test_concurrency_limit_is_enforced() -> None:
    settings = _settings(max_concurrent_requests=2, max_requests_per_run=10)
    client = CapturingClient()
    cases = tuple(_case().model_copy(update={"id": f"case-{index}"}) for index in range(6))
    await _executor(client, settings).execute("http://fixture.test", cases)
    assert client.max_active == 2


@pytest.mark.asyncio
async def test_request_body_size_and_executable_content_limits() -> None:
    client = CapturingClient()
    oversized_settings = _settings(http_max_request_body_bytes=10)
    oversized = await _executor(client, oversized_settings).execute(
        "http://fixture.test", (_case(json_body={"value": "x" * 50}),)
    )
    assert oversized.results[0].classification == "request_body_too_large"

    executable = await _executor(client).execute(
        "http://fixture.test", (_case(json_body={"value": "eval(user_input)"}),)
    )
    assert executable.results[0].classification == "executable_content_forbidden"
    assert client.requests == []


@pytest.mark.asyncio
async def test_response_size_limit() -> None:
    settings = _settings(http_max_response_bytes=100)
    client = await _fixture_client(settings)
    try:
        response = await _executor(client, settings).execute(
            "http://fixture.test", (_case(path="/oversized"),)
        )
    finally:
        await client.aclose()
    assert response.results[0].classification == "response_too_large"


@pytest.mark.asyncio
async def test_timeout_is_classified() -> None:
    settings = _settings(http_read_timeout_seconds=0.01)
    client = await _fixture_client(settings)
    try:
        response = await _executor(client, settings).execute(
            "http://fixture.test", (_case(path="/delay"),)
        )
    finally:
        await client.aclose()
    assert response.results[0].status is ExecutionStatus.TIMEOUT


@pytest.mark.asyncio
async def test_404_and_malformed_json_are_captured_without_validation() -> None:
    settings = _settings()
    client = await _fixture_client(settings)
    try:
        missing = _case(path="/pets/{pet_id}", path_parameters={"pet_id": "missing"})
        malformed = _case(path="/malformed-json").model_copy(update={"id": "malformed"})
        response = await _executor(client, settings).execute(
            "http://fixture.test", (missing, malformed)
        )
    finally:
        await client.aclose()
    assert response.results[0].status_code == 404
    assert response.results[0].status is ExecutionStatus.PASSED_EXECUTION
    assert response.results[1].response_excerpt == "{not-json"


@pytest.mark.asyncio
async def test_fixture_500_is_safely_captured_as_received_response() -> None:
    settings = _settings()
    client = await _fixture_client(settings)
    try:
        response = await _executor(client, settings).execute(
            "http://fixture.test", (_case(path="/failure"),)
        )
    finally:
        await client.aclose()
    assert response.results[0].status is ExecutionStatus.PASSED_EXECUTION
    assert response.results[0].status_code == 500
    assert "fixture-internal-detail" not in response.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "classification"),
    [
        ("/redirect-local", "redirects_disabled"),
        ("/redirect-external", "redirect_origin_forbidden"),
        ("/redirect-blocked", "redirect_origin_forbidden"),
    ],
)
async def test_redirects_are_never_followed(path: str, classification: str) -> None:
    settings = _settings()
    client = await _fixture_client(settings)
    try:
        response = await _executor(client, settings).execute(
            "http://fixture.test", (_case(path=path),)
        )
    finally:
        await client.aclose()
    assert response.results[0].status is ExecutionStatus.BLOCKED
    assert response.results[0].classification == classification
    assert response.results[0].status_code == 302


@pytest.mark.asyncio
async def test_network_failure_is_classified_without_raw_details() -> None:
    failure = httpx.ConnectError("internal fixture detail")
    response = await _executor(CapturingClient(failure)).execute("http://fixture.test", (_case(),))
    assert response.results[0].status is ExecutionStatus.NETWORK_ERROR
    assert "internal fixture detail" not in response.model_dump_json()


def test_production_http_client_disables_ambient_proxy_and_redirects() -> None:
    client = SafeHttpxClient(_settings())
    try:
        assert client._client._trust_env is False  # type: ignore[attr-defined]
        assert client._client.follow_redirects is False  # type: ignore[attr-defined]
    finally:
        asyncio.run(client.aclose())
