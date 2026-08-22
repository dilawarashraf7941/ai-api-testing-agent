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
    TRACE = "TRACE"
    CONNECT = "CONNECT"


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
    """Normalized OpenAPI operation without invented values."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    operation_id: str | None = Field(default=None, min_length=1, max_length=200)
    method: HttpMethod
    path: str = Field(min_length=1, max_length=2048)
    summary: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=20_000)
    parameters: tuple["OpenApiParameter", ...] = Field(default=(), max_length=500)
    request_body: "OpenApiRequestBody | None" = None
    responses: tuple["OpenApiResponse", ...] = Field(default=(), max_length=100)
    security: tuple[dict[str, tuple[str, ...]], ...] | None = Field(default=None, max_length=100)

    @field_validator("path")
    @classmethod
    def require_relative_api_path(cls, value: str) -> str:
        if not value.startswith("/") or value.startswith("//"):
            raise ValueError("path must be an absolute-path reference")
        return value


class OpenApiParameter(BaseModel):
    """Normalized OpenAPI parameter."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(min_length=1, max_length=500)
    location: str = Field(alias="in", pattern=r"^(query|header|path|cookie)$")
    required: bool | None = None
    description: str | None = Field(default=None, max_length=20_000)
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")


class OpenApiRequestBody(BaseModel):
    """Normalized request body schemas keyed by media type."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    required: bool | None = None
    description: str | None = Field(default=None, max_length=20_000)
    content: dict[str, dict[str, Any] | None] = Field(default_factory=dict, max_length=100)


class OpenApiResponse(BaseModel):
    """Normalized response schemas for one status key."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    status_code: str = Field(pattern=r"^(default|[1-5](?:\d{2}|XX))$")
    description: str | None = Field(default=None, max_length=20_000)
    content: dict[str, dict[str, Any] | None] = Field(default_factory=dict, max_length=100)
