"""Integration tests for the safe execution API boundary."""

import httpx
from fastapi.testclient import TestClient
from tests.fixtures.local_api import fixture_app

from ai_api_testing_agent.api.dependencies import get_test_executor
from ai_api_testing_agent.config.settings import Settings
from ai_api_testing_agent.domain.models.http import HttpMethod
from ai_api_testing_agent.domain.models.testing import ApiTestCase
from ai_api_testing_agent.domain.policies.execution_policy import ExecutionPolicy
from ai_api_testing_agent.integrations.http.client import SafeHttpxClient
from ai_api_testing_agent.integrations.http.url_validator import (
    SafeUrlBuilder,
    UrlSecurityPolicy,
)
from ai_api_testing_agent.main import create_app
from ai_api_testing_agent.services.test_executor import TestExecutor as ExecutorService


class FixtureResolver:
    async def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        return ("127.0.0.1",)


def _test_case() -> ApiTestCase:
    return ApiTestCase(
        id="api-execution",
        name="Execute fixture health",
        operation_reference="GET /health",
        operation_id="health",
        method=HttpMethod.GET,
        relative_path="/health",
        expected_status_codes=frozenset({200}),
        rationale="Exercises the controlled fixture.",
    )


def _executor() -> ExecutorService:
    settings = Settings(
        _env_file=None,
        app_env="test",
        allow_private_networks=True,
        allowed_target_hosts="fixture.test",
    )
    transport = httpx.ASGITransport(app=fixture_app, raise_app_exceptions=False)
    raw_client = httpx.AsyncClient(transport=transport, trust_env=False, follow_redirects=False)
    client = SafeHttpxClient(settings, raw_client)
    builder = SafeUrlBuilder(
        FixtureResolver(),
        UrlSecurityPolicy(
            app_env="test",
            allow_private_networks=True,
            allowed_target_hosts=frozenset({"fixture.test"}),
        ),
    )
    return ExecutorService(client, builder, ExecutionPolicy(), settings)


def test_execution_endpoint_returns_bounded_transport_result() -> None:
    executor = _executor()
    app = create_app()
    app.dependency_overrides[get_test_executor] = lambda: executor
    payload = {
        "target_base_url": "http://fixture.test",
        "test_cases": [_test_case().model_dump(mode="json")],
    }

    with TestClient(app) as client:
        response = client.post("/api/v1/test-runs/execute", json=payload)

    result = response.json()["results"][0]
    assert response.status_code == 200
    assert result["test_case_id"] == "api-execution"
    assert result["request_method"] == "GET"
    assert result["status"] == "PASSED_EXECUTION"
    assert result["status_code"] == 200
    assert result["response_excerpt"] == '{"status":"ok"}'
    assert result["classification"] is None


def test_execution_endpoint_returns_safe_validation_error() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/test-runs/execute",
            json={"target_base_url": "http://fixture.test", "test_cases": "not-a-list"},
        )
    assert response.status_code == 422
    assert response.json() == {"code": "invalid_request", "message": "The request is invalid."}
    assert "traceback" not in response.text.lower()
