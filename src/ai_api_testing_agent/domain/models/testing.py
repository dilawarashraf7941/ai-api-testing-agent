"""Test and report contracts for future phases."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai_api_testing_agent.domain.models.http import HttpMethod


class AssertionOperator(StrEnum):
    EXISTS = "exists"
    EQUALS = "equals"
    TYPE_IS = "type_is"


class TestAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    operator: AssertionOperator
    path: str = Field(min_length=1, max_length=500)
    expected: Any | None = None

    @model_validator(mode="after")
    def require_expected_for_comparison(self) -> "TestAssertion":
        if (
            self.operator in {AssertionOperator.EQUALS, AssertionOperator.TYPE_IS}
            and self.expected is None
        ):
            raise ValueError("expected is required for this operator")
        return self


class ApiTestCase(BaseModel):
    """Strict declarative test case; it cannot carry executable code."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    test_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
    name: str = Field(min_length=1, max_length=200)
    operation_id: str = Field(min_length=1, max_length=200)
    method: HttpMethod
    relative_path: str = Field(min_length=1, max_length=2048)
    expected_status_codes: frozenset[int] = Field(min_length=1, max_length=10)
    assertions: tuple[TestAssertion, ...] = Field(default=(), max_length=20)

    @model_validator(mode="after")
    def validate_safe_shape(self) -> "ApiTestCase":
        if not self.relative_path.startswith("/") or self.relative_path.startswith("//"):
            raise ValueError("relative_path must be an absolute-path reference")
        if any(code < 100 or code > 599 for code in self.expected_status_codes):
            raise ValueError("expected status codes must be between 100 and 599")
        return self


class TestOutcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    BLOCKED = "blocked"


class TestResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    test_id: str = Field(min_length=1, max_length=100)
    outcome: TestOutcome
    duration_seconds: float = Field(ge=0)
    message: str = Field(min_length=1, max_length=2000)


class TestReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: str = Field(min_length=1, max_length=100)
    results: tuple[TestResult, ...] = Field(default=(), max_length=1000)
