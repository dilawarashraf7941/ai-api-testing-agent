"""Strict contracts for deterministic response validation."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ValidationStatus(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    SKIPPED = "SKIPPED"
    VALIDATION_ERROR = "VALIDATION_ERROR"


class CheckStatus(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    UNAVAILABLE = "UNAVAILABLE"


class CheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: CheckStatus
    reason: str = Field(min_length=1, max_length=500)


class AssertionValidationResult(CheckResult):
    assertion_type: str = Field(min_length=1, max_length=50)
    path: str | None = Field(default=None, max_length=500)


class ResponseValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    test_case_id: str = Field(min_length=1, max_length=100)
    status: ValidationStatus
    status_result: CheckResult
    content_type_result: CheckResult
    schema_result: CheckResult
    assertion_results: tuple[AssertionValidationResult, ...] = Field(max_length=20)
    failure_reasons: tuple[str, ...] = Field(default=(), max_length=50)
    response_excerpt: str | None = Field(default=None, max_length=65_536)
