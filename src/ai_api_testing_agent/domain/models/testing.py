"""Strict declarative test-generation and future result contracts."""

import re
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from ai_api_testing_agent.domain.models.http import HttpMethod

ScalarValue = str | int | float | bool


class FieldType(StrEnum):
    STRING = "string"
    NUMBER = "number"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    OBJECT = "object"
    ARRAY = "array"
    NULL = "null"


class StatusEqualsAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    type: Literal["status_equals"]
    expected: int = Field(ge=100, le=599)


class FieldExistsAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    type: Literal["field_exists"]
    path: str = Field(min_length=1, max_length=500, pattern=r"^\$(?:\.|\[)")


class FieldTypeAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    type: Literal["field_type"]
    path: str = Field(min_length=1, max_length=500, pattern=r"^\$(?:\.|\[)")
    expected: FieldType


class NumericMinAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    type: Literal["numeric_min"]
    path: str = Field(min_length=1, max_length=500, pattern=r"^\$(?:\.|\[)")
    minimum: float


class NumericMaxAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    type: Literal["numeric_max"]
    path: str = Field(min_length=1, max_length=500, pattern=r"^\$(?:\.|\[)")
    maximum: float


class StringPatternAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    type: Literal["string_pattern"]
    path: str = Field(min_length=1, max_length=500, pattern=r"^\$(?:\.|\[)")
    pattern: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_pattern(self) -> Self:
        try:
            re.compile(self.pattern)
        except re.error as exc:
            raise ValueError("pattern must be a valid regular expression") from exc
        return self


TestAssertion = Annotated[
    StatusEqualsAssertion
    | FieldExistsAssertion
    | FieldTypeAssertion
    | NumericMinAssertion
    | NumericMaxAssertion
    | StringPatternAssertion,
    Field(discriminator="type"),
]


class ApiTestCase(BaseModel):
    """Strict test data containing no callback, URL, or expression fields."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
    name: str = Field(min_length=1, max_length=200)
    operation_reference: str = Field(min_length=1, max_length=2300)
    operation_id: str | None = Field(default=None, min_length=1, max_length=200)
    method: HttpMethod
    relative_path: str = Field(min_length=1, max_length=2048)
    path_parameters: dict[str, ScalarValue] = Field(default_factory=dict, max_length=100)
    query_parameters: dict[str, ScalarValue] = Field(default_factory=dict, max_length=100)
    headers: dict[str, str] = Field(default_factory=dict, max_length=100)
    json_body: JsonValue = None
    expected_status_codes: frozenset[int] = Field(min_length=1, max_length=10)
    assertions: tuple[TestAssertion, ...] = Field(default=(), max_length=20)
    rationale: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_shape(self) -> Self:
        if not self.relative_path.startswith("/") or self.relative_path.startswith("//"):
            raise ValueError("relative_path must be an absolute-path reference")
        if any(code < 100 or code > 599 for code in self.expected_status_codes):
            raise ValueError("expected status codes must be between 100 and 599")
        return self


class GeneratedTestCaseBatch(BaseModel):
    """Top-level structured response requested from the provider."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    test_cases: tuple[ApiTestCase, ...] = Field(min_length=1, max_length=1000)


class TestGenerationResponse(BaseModel):
    """Public accepted-generation response."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    operation_count: int = Field(ge=0)
    test_case_count: int = Field(ge=0)
    test_cases: tuple[ApiTestCase, ...]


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
