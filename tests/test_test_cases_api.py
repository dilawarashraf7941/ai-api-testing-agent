"""Integration tests for OpenAPI-to-generated-test API flow."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response
from pytest import LogCaptureFixture, MonkeyPatch

from ai_api_testing_agent.api.dependencies import get_llm_provider
from ai_api_testing_agent.config.settings import get_settings
from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.llm import LlmRequest, LlmResponse
from ai_api_testing_agent.main import create_app

FIXTURE = Path(__file__).parent / "fixtures" / "openapi" / "valid-3.0.yaml"


class ApiFakeProvider:
    def __init__(self, content: str | AppError) -> None:
        self.content = content
        self.calls = 0

    async def generate_structured(self, request: LlmRequest) -> LlmResponse:
        self.calls += 1
        if isinstance(self.content, AppError):
            raise self.content
        return LlmResponse(content=self.content, provider_request_id="api-fake")


def _generated_response() -> str:
    return json.dumps(
        {
            "test_cases": [
                {
                    "id": "get-pet-success",
                    "name": "Get an existing pet",
                    "operation_reference": "GET /pets/{petId}",
                    "operation_id": "getPet",
                    "method": "GET",
                    "relative_path": "/pets/{petId}",
                    "path_parameters": {"petId": "pet-123"},
                    "query_parameters": {"verbose": True},
                    "headers": {},
                    "json_body": None,
                    "expected_status_codes": [200],
                    "assertions": [{"type": "status_equals", "expected": 200}],
                    "rationale": "Confirms an existing pet can be retrieved.",
                }
            ]
        }
    )


def _post_fixture(client: TestClient) -> Response:
    return client.post(
        "/api/v1/test-cases/generate",
        files={"file": ("openapi.yaml", FIXTURE.read_bytes(), "application/yaml")},
    )


def test_generate_endpoint_integrates_ingestion_fake_llm_and_validation() -> None:
    provider = ApiFakeProvider(_generated_response())
    app = create_app()
    app.dependency_overrides[get_llm_provider] = lambda: provider

    with TestClient(app) as client:
        response = _post_fixture(client)

    assert response.status_code == 200
    body = response.json()
    assert body["operation_count"] == 1
    assert body["test_case_count"] == 1
    assert body["test_cases"][0]["relative_path"] == "/pets/{petId}"
    assert provider.calls == 1


def test_generate_endpoint_reports_missing_llm_configuration(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        response = _post_fixture(client)

    assert response.status_code == 503
    assert response.json() == {
        "code": "missing_llm_configuration",
        "message": "LLM configuration is required for test generation.",
    }


def test_generate_endpoint_rejects_unknown_provider(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "unknown-provider")
    monkeypatch.setenv("LLM_API_KEY", "test-only-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        response = _post_fixture(client)

    assert response.status_code == 503
    assert response.json()["code"] == "invalid_llm_configuration"


def test_provider_failure_does_not_leak_secret_to_response_or_logs(
    caplog: LogCaptureFixture,
) -> None:
    secret = "phase-three-secret-value"
    provider = ApiFakeProvider(
        AppError(code="llm_unavailable", safe_message="Provider unavailable.", status_code=503)
    )
    app = create_app()
    app.dependency_overrides[get_llm_provider] = lambda: provider

    with TestClient(app) as client:
        response = _post_fixture(client)

    assert response.status_code == 503
    assert secret not in response.text
    assert secret not in caplog.text
