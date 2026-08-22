"""OpenAPI inspection response contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ai_api_testing_agent.domain.models.http import ApiOperation


class OpenApiInfo(BaseModel):
    """Selected non-sensitive metadata from the uploaded document."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    title: str = Field(min_length=1, max_length=500)
    version: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=20_000)


class SpecificationInspection(BaseModel):
    """Validated and normalized inspection output."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    openapi_version: str = Field(pattern=r"^3\.(?:0|1)\.\d+$")
    format: Literal["json", "yaml"]
    info: OpenApiInfo
    operation_count: int = Field(ge=0)
    operations: tuple[ApiOperation, ...]
