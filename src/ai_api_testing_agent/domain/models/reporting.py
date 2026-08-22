"""Canonical strict models for stateless test-run reporting."""

import json
from datetime import datetime
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai_api_testing_agent.domain.models.execution import ExecutionResult, ExecutionStatus
from ai_api_testing_agent.domain.models.http import HttpMethod
from ai_api_testing_agent.domain.models.testing import ApiTestCase
from ai_api_testing_agent.domain.models.validation import (
    AssertionValidationResult,
    CheckResult,
    ResponseValidationResult,
    ValidationStatus,
)


class ReportStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    ERROR = "ERROR"


class ReportRunMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
    started_at: datetime
    completed_at: datetime
    duration_seconds: float = Field(ge=0)
    environment: str = Field(min_length=1, max_length=100)
    tool: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=50)


class SpecificationReportSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    openapi_version: str = Field(min_length=1, max_length=50)
    endpoint_count: int = Field(ge=0, le=100_000)
    tested_operation_count: int = Field(ge=0, le=100_000)
    skipped_operation_count: int = Field(ge=0, le=100_000)


class ReportSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    total_tests: int = Field(ge=0)
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    blocked: int = Field(ge=0)
    skipped: int = Field(ge=0)
    execution_errors: int = Field(ge=0)
    validation_errors: int = Field(ge=0)


class ReportTestResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    test_case_id: str = Field(min_length=1, max_length=100)
    test_name: str = Field(min_length=1, max_length=200)
    method: HttpMethod
    relative_path: str = Field(min_length=1, max_length=2048)
    execution_status: ExecutionStatus
    validation_status: ValidationStatus
    expected_status_codes: tuple[int, ...] = Field(min_length=1, max_length=10)
    actual_status_code: int | None = Field(default=None, ge=100, le=599)
    content_type_result: CheckResult
    schema_result: CheckResult
    assertion_results: tuple[AssertionValidationResult, ...] = Field(max_length=20)
    failure_reasons: tuple[str, ...] = Field(default=(), max_length=50)
    safety_warnings: tuple[str, ...] = Field(default=(), max_length=20)
    response_excerpt: str | None = Field(default=None, max_length=65_536)
    elapsed_seconds: float = Field(ge=0)


class CanonicalTestReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    metadata: ReportRunMetadata
    specification: SpecificationReportSummary
    target_origin: str = Field(min_length=1, max_length=2048)
    status: ReportStatus
    summary: ReportSummary
    results: tuple[ReportTestResult, ...] = Field(max_length=1000)


class ReportTestInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    test_case: ApiTestCase
    execution: ExecutionResult
    validation: ResponseValidationResult
    safety_warnings: tuple[str, ...] = Field(default=(), max_length=20)

    @field_validator("test_case", mode="before")
    @classmethod
    def preserve_strict_test_case(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return ApiTestCase.model_validate_json(json.dumps(value))
        return value

    @model_validator(mode="after")
    def matching_identifiers(self) -> Self:
        identifiers = {
            self.test_case.id,
            self.execution.test_case_id,
            self.validation.test_case_id,
        }
        if len(identifiers) != 1:
            raise ValueError("test case, execution, and validation identifiers must match")
        return self


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
    started_at: datetime
    completed_at: datetime
    environment: str = Field(min_length=1, max_length=100)
    openapi_version: str = Field(min_length=1, max_length=50)
    endpoint_count: int = Field(ge=0, le=100_000)
    tested_operation_count: int = Field(ge=0, le=100_000)
    skipped_operation_count: int = Field(ge=0, le=100_000)
    target_base_url: str = Field(min_length=1, max_length=2048)
    tests: tuple[ReportTestInput, ...] = Field(default=(), max_length=1000)

    @model_validator(mode="after")
    def valid_time_range(self) -> Self:
        if self.completed_at < self.started_at:
            raise ValueError("completed_at must not precede started_at")
        return self
