"""Transport-neutral HTTP contracts."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class HttpMethod(StrEnum):
    GET = "GET"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


class HttpRequest(BaseModel):
    """Declarative request passed to a future HTTP client implementation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    method: HttpMethod
    url: str = Field(min_length=1, max_length=2048)
    headers: dict[str, str] = Field(default_factory=dict)
    json_body: dict[str, Any] | list[Any] | None = None


class HttpResponse(BaseModel):
    """Bounded response returned by a future HTTP client implementation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    status_code: int = Field(ge=100, le=599)
    headers: dict[str, str] = Field(default_factory=dict)
    body: bytes = Field(max_length=10_485_760)
    elapsed_seconds: float = Field(ge=0)


class ApiOperation(BaseModel):
    """Normalized API operation contract for later phases."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    operation_id: str = Field(min_length=1, max_length=200)
    method: HttpMethod
    path: str = Field(min_length=1, max_length=2048)
    summary: str | None = Field(default=None, max_length=1000)

    @field_validator("path")
    @classmethod
    def require_relative_api_path(cls, value: str) -> str:
        if not value.startswith("/") or value.startswith("//"):
            raise ValueError("path must be an absolute-path reference")
        return value
