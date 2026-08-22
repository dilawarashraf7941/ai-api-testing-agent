"""Domain contract validation tests."""

import pytest
from pydantic import ValidationError

from ai_api_testing_agent.domain.models.http import ApiOperation, HttpMethod, HttpResponse
from ai_api_testing_agent.domain.models.testing import (
    ApiTestCase,
    AssertionOperator,
)
from ai_api_testing_agent.domain.models.testing import (
    TestAssertion as AssertionContract,
)


def test_operation_rejects_absolute_url() -> None:
    with pytest.raises(ValidationError):
        ApiOperation(operation_id="list-users", method=HttpMethod.GET, path="https://example.com")


def test_response_rejects_invalid_status() -> None:
    with pytest.raises(ValidationError):
        HttpResponse(status_code=99, body=b"", elapsed_seconds=0)


def test_assertion_rejects_missing_expected_value() -> None:
    with pytest.raises(ValidationError):
        AssertionContract(operator=AssertionOperator.EQUALS, path="$.id")


def test_test_case_rejects_extra_executable_field() -> None:
    with pytest.raises(ValidationError):
        ApiTestCase(
            test_id="case-1",
            name="List users",
            operation_id="list-users",
            method=HttpMethod.GET,
            relative_path="/users",
            expected_status_codes=frozenset({200}),
            code="assert True",
        )
