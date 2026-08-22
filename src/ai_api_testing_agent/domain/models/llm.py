"""Provider-neutral LLM contracts."""

from pydantic import BaseModel, ConfigDict, Field


class LlmRequest(BaseModel):
    """Bounded request for a future structured-output provider."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    system_prompt: str = Field(min_length=1, max_length=20_000)
    user_prompt: str = Field(min_length=1, max_length=50_000)
    schema_name: str = Field(min_length=1, max_length=100)
    max_output_bytes: int = Field(ge=1_000, le=1_000_000)


class LlmResponse(BaseModel):
    """Raw structured payload returned for subsequent strict validation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    content: str = Field(min_length=1, max_length=100_000)
    provider_request_id: str | None = Field(default=None, max_length=200)
