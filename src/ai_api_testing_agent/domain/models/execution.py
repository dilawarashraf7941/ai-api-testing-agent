"""Strict contracts for safe HTTP execution without response validation."""

import json
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ai_api_testing_agent.domain.models.http import HttpMethod
from ai_api_testing_agent.domain.models.testing import ApiTestCase


class ExecutionStatus(StrEnum):
    PASSED_EXECUTION = "PASSED_EXECUTION"
    FAILED_EXECUTION = "FAILED_EXECUTION"
    BLOCKED = "BLOCKED"
    TIMEOUT = "TIMEOUT"
    NETWORK_ERROR = "NETWORK_ERROR"
    INVALID_REQUEST = "INVALID_REQUEST"


class ExecutionResult(BaseModel):
    """Bounded transport outcome; it makes no assertion about API correctness."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    test_case_id: str = Field(min_length=1, max_length=100)
    request_method: HttpMethod
    relative_path: str = Field(min_length=1, max_length=2048)
    status: ExecutionStatus
    status_code: int | None = Field(default=None, ge=100, le=599)
    response_headers: dict[str, str] = Field(default_factory=dict, max_length=200)
    response_excerpt: str | None = Field(default=None, max_length=65_536)
    response_body: bytes = Field(default=b"", max_length=10_485_760, exclude=True, repr=False)
    elapsed_seconds: float = Field(ge=0)
    classification: str | None = Field(default=None, max_length=100)
    reason: str | None = Field(default=None, max_length=500)


class ExecutionRequest(BaseModel):
    """Client input containing no mutable security policy."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    target_base_url: str = Field(min_length=1, max_length=2048)
    test_cases: tuple[ApiTestCase, ...] = Field(min_length=1, max_length=1000)

    @field_validator("test_cases", mode="before")
    @classmethod
    def validate_strict_test_cases(cls, value: Any) -> Any:
        """Preserve strict test contracts when FastAPI has already decoded JSON."""
        if not isinstance(value, list | tuple):
            return value
        return tuple(
            ApiTestCase.model_validate_json(json.dumps(item)) if isinstance(item, dict) else item
            for item in value
        )


class ExecutionResponse(BaseModel):
    """Results from one bounded execution run."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    result_count: int = Field(ge=0)
    results: tuple[ExecutionResult, ...]
