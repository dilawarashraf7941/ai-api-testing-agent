"""Tests for safe mapping at the official OpenAI SDK boundary."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from openai import APIConnectionError, APITimeoutError

from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.http import HttpMethod
from ai_api_testing_agent.domain.models.llm import LlmRequest
from ai_api_testing_agent.domain.models.testing import ApiTestCase, GeneratedTestCaseBatch
from ai_api_testing_agent.integrations.llm.openai_provider import OpenAiLlmProvider


def _request() -> LlmRequest:
    return LlmRequest(
        system_prompt="Return structured test data.",
        user_prompt='{"operations":[]}',
        schema_name="generated_api_test_cases",
        max_output_bytes=10_000,
    )


def _provider_with_outcome(outcome: object) -> OpenAiLlmProvider:
    provider = OpenAiLlmProvider("test-key", "test-model", 1)
    parse = AsyncMock(side_effect=outcome if isinstance(outcome, Exception) else None)
    if not isinstance(outcome, Exception):
        parse.return_value = outcome
    provider._client = SimpleNamespace(  # type: ignore[assignment]
        responses=SimpleNamespace(parse=parse)
    )
    return provider


@pytest.mark.asyncio
async def test_provider_serializes_structured_pydantic_output() -> None:
    test_case = ApiTestCase.model_validate(
        {
            "id": "case-1",
            "name": "List pets",
            "operation_reference": "GET /pets",
            "operation_id": "listPets",
            "method": HttpMethod.GET,
            "relative_path": "/pets",
            "expected_status_codes": frozenset({200}),
            "rationale": "Checks the collection.",
        }
    )
    parsed = GeneratedTestCaseBatch(test_cases=(test_case,))
    provider = _provider_with_outcome(SimpleNamespace(output_parsed=parsed, id="response-1"))

    response = await provider.generate_structured(_request())

    assert GeneratedTestCaseBatch.model_validate_json(response.content) == parsed
    assert response.provider_request_id == "response-1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider_error", "expected_code"),
    [
        (APITimeoutError(httpx.Request("POST", "https://api.openai.com")), "llm_timeout"),
        (
            APIConnectionError(
                message="raw-provider-secret",
                request=httpx.Request("POST", "https://api.openai.com"),
            ),
            "llm_unavailable",
        ),
        (RuntimeError("raw-provider-secret"), "llm_unavailable"),
    ],
)
async def test_provider_maps_raw_failures_to_safe_errors(
    provider_error: Exception, expected_code: str
) -> None:
    provider = _provider_with_outcome(provider_error)

    with pytest.raises(AppError) as error:
        await provider.generate_structured(_request())

    assert error.value.code == expected_code
    assert "raw-provider-secret" not in error.value.safe_message
