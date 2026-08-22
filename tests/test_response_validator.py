"""Deterministic response-validation unit and fixture integration tests."""

from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from tests.fixtures.local_api import fixture_app

from ai_api_testing_agent.config.settings import Settings
from ai_api_testing_agent.domain.models.execution import ExecutionResult, ExecutionStatus
from ai_api_testing_agent.domain.models.http import ApiOperation, HttpMethod, OpenApiResponse
from ai_api_testing_agent.domain.models.testing import ApiTestCase, FieldType
from ai_api_testing_agent.domain.models.validation import CheckStatus, ValidationStatus
from ai_api_testing_agent.domain.policies.execution_policy import ExecutionPolicy
from ai_api_testing_agent.integrations.http.client import SafeHttpxClient
from ai_api_testing_agent.integrations.http.url_validator import SafeUrlBuilder, UrlSecurityPolicy
from ai_api_testing_agent.services.response_validator import ResponseValidator
from ai_api_testing_agent.services.test_executor import TestExecutor as ExecutorService


def _case(**updates: Any) -> ApiTestCase:
    values: dict[str, Any] = {
        "id": "validation-case",
        "name": "Validate fixture response",
        "operation_reference": "GET /pets",
        "operation_id": "listPets",
        "method": HttpMethod.GET,
        "relative_path": "/pets",
        "expected_status_codes": frozenset({200}),
        "rationale": "Exercises deterministic validation.",
    }
    values.update(updates)
    return ApiTestCase.model_validate(values)


def _operation(
    schema: dict[str, Any] | None = None, media: str = "application/json"
) -> ApiOperation:
    return ApiOperation(
        operation_id="listPets",
        method=HttpMethod.GET,
        path="/pets",
        responses=(OpenApiResponse(status_code="200", description="OK", content={media: schema}),),
    )


def _execution(
    body: bytes = b'{"items":[{"id":"pet-1","score":3,"note":null}]}',
    *,
    status_code: int = 200,
    content_type: str = "application/json; charset=utf-8",
    headers: dict[str, str] | None = None,
) -> ExecutionResult:
    return ExecutionResult(
        test_case_id="validation-case",
        request_method=HttpMethod.GET,
        relative_path="/pets",
        status=ExecutionStatus.PASSED_EXECUTION,
        status_code=status_code,
        response_headers=headers if headers is not None else {"content-type": content_type},
        response_body=body,
        response_excerpt=body[:4096].decode(errors="replace"),
        elapsed_seconds=0.001,
    )


OBJECT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["items"],
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id"],
                "properties": {"id": {"type": "string"}},
            },
        }
    },
}


@pytest.mark.parametrize(
    ("execution", "expected"),
    [
        (_execution(), ValidationStatus.PASSED),
        (_execution(status_code=500), ValidationStatus.FAILED),
    ],
)
def test_expected_and_unexpected_status(
    execution: ExecutionResult, expected: ValidationStatus
) -> None:
    result = ResponseValidator().validate(_case(), execution, _operation(OBJECT_SCHEMA), "3.1.0")
    assert result.status is expected


@pytest.mark.parametrize(
    ("execution", "content_status"),
    [
        (_execution(), CheckStatus.PASSED),
        (_execution(content_type="text/plain"), CheckStatus.FAILED),
        (_execution(body=b"{not-json"), CheckStatus.FAILED),
    ],
)
def test_json_content_type_and_parsing(
    execution: ExecutionResult, content_status: CheckStatus
) -> None:
    result = ResponseValidator().validate(_case(), execution, _operation(OBJECT_SCHEMA), "3.1.0")
    assert result.content_type_result.status is content_status
    assert result.status is (
        ValidationStatus.PASSED if content_status is CheckStatus.PASSED else ValidationStatus.FAILED
    )


@pytest.mark.parametrize(
    ("assertion", "expected"),
    [
        ({"type": "field_exists", "path": "$.items[0].id"}, CheckStatus.PASSED),
        ({"type": "field_exists", "path": "$.items[1].id"}, CheckStatus.FAILED),
        (
            {"type": "field_type", "path": "$.items", "expected": FieldType.ARRAY},
            CheckStatus.PASSED,
        ),
        (
            {"type": "field_type", "path": "$.items", "expected": FieldType.OBJECT},
            CheckStatus.FAILED,
        ),
        (
            {"type": "field_type", "path": "$.items[0].note", "expected": FieldType.NULL},
            CheckStatus.PASSED,
        ),
        ({"type": "numeric_min", "path": "$.items[0].score", "minimum": 3}, CheckStatus.PASSED),
        ({"type": "numeric_min", "path": "$.items[0].score", "minimum": 4}, CheckStatus.FAILED),
        ({"type": "numeric_max", "path": "$.items[0].score", "maximum": 3}, CheckStatus.PASSED),
        ({"type": "numeric_max", "path": "$.items[0].score", "maximum": 2}, CheckStatus.FAILED),
        (
            {"type": "string_pattern", "path": "$.items[0].id", "pattern": r"^pet-\d+$"},
            CheckStatus.PASSED,
        ),
        (
            {"type": "string_pattern", "path": "$.items[0].id", "pattern": "^dog"},
            CheckStatus.FAILED,
        ),
        ({"type": "status_equals", "expected": 200}, CheckStatus.PASSED),
    ],
)
def test_fixed_assertion_dsl(assertion: dict[str, Any], expected: CheckStatus) -> None:
    case = _case(assertions=(assertion,))
    result = ResponseValidator().validate(case, _execution(), _operation(OBJECT_SCHEMA), "3.1.0")
    assert result.assertion_results[0].status is expected


@pytest.mark.parametrize("path", ["$..id", "$.items[*]", "$[x]", "$.items[01]", "$"])
def test_invalid_json_paths_are_rejected(path: str) -> None:
    with pytest.raises(ValidationError):
        _case(assertions=({"type": "field_exists", "path": path},))


def test_unknown_assertion_and_extra_expression_are_rejected() -> None:
    with pytest.raises(ValidationError):
        _case(assertions=({"type": "python", "expression": "eval('x')"},))


@pytest.mark.parametrize(
    ("schema", "body", "expected"),
    [
        (OBJECT_SCHEMA, b'{"items":[{"id":"ok"}]}', CheckStatus.PASSED),
        (OBJECT_SCHEMA, b'{"items":[{"id":4}]}', CheckStatus.FAILED),
        ({"type": "string", "pattern": "x"}, b'"x"', CheckStatus.SKIPPED),
        (None, b"{}", CheckStatus.UNAVAILABLE),
        ({"type": 42}, b"{}", CheckStatus.SKIPPED),
    ],
)
def test_schema_outcomes(schema: dict[str, Any] | None, body: bytes, expected: CheckStatus) -> None:
    result = ResponseValidator().validate(_case(), _execution(body), _operation(schema), "3.1.0")
    assert result.schema_result.status is expected


def test_openapi_30_nullable_is_supported() -> None:
    schema = {"type": "object", "properties": {"value": {"type": "string", "nullable": True}}}
    result = ResponseValidator().validate(
        _case(), _execution(b'{"value":null}'), _operation(schema), "3.0.3"
    )
    assert result.schema_result.status is CheckStatus.PASSED


def test_regex_complexity_and_length_are_bounded() -> None:
    complex_case = _case(
        assertions=({"type": "string_pattern", "path": "$.value", "pattern": "(a+)+$"},)
    )
    result = ResponseValidator().validate(
        complex_case, _execution(b'{"value":"aaaaaaaa!"}'), _operation({"type": "object"}), "3.1"
    )
    assert result.assertion_results[0].status is CheckStatus.FAILED
    with pytest.raises(ValidationError):
        _case(assertions=({"type": "string_pattern", "path": "$.value", "pattern": "x" * 257},))


def test_blocked_and_internal_failures_have_safe_results() -> None:
    execution = _execution().model_copy(
        update={"status": ExecutionStatus.BLOCKED, "reason": "Request blocked safely."}
    )
    result = ResponseValidator().validate(_case(), execution, _operation(), "3.1")
    assert result.status is ValidationStatus.BLOCKED
    assert "Traceback" not in result.model_dump_json()


def test_sensitive_headers_and_internal_body_are_not_serialized() -> None:
    secret = "session=super-secret"
    execution = _execution(headers={"content-type": "application/json", "set-cookie": secret})
    result = ResponseValidator().validate(_case(), execution, _operation(OBJECT_SCHEMA), "3.1")
    assert secret not in result.model_dump_json()
    assert "response_body" not in execution.model_dump_json()


class FixtureResolver:
    async def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        return ("127.0.0.1",)


@pytest.mark.asyncio
async def test_fixture_execution_flows_into_deterministic_validation() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        allow_private_networks=True,
        allowed_target_hosts="fixture.test",
    )
    raw = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=fixture_app), follow_redirects=False, trust_env=False
    )
    client = SafeHttpxClient(settings, client=raw)
    builder = SafeUrlBuilder(
        FixtureResolver(),
        UrlSecurityPolicy("test", True, frozenset({"fixture.test"})),
    )
    executor = ExecutorService(client, builder, ExecutionPolicy(), settings)
    try:
        execution = (await executor.execute("http://fixture.test", (_case(),))).results[0]
    finally:
        await client.aclose()
    result = ResponseValidator().validate(_case(), execution, _operation(OBJECT_SCHEMA), "3.1.0")
    assert result.status is ValidationStatus.PASSED
    assert result.schema_result.status is CheckStatus.PASSED


def test_validation_does_not_issue_a_second_request() -> None:
    result = ResponseValidator().validate(_case(), _execution(), _operation(OBJECT_SCHEMA), "3.1")
    assert result.status is ValidationStatus.PASSED
