"""Official OpenAI SDK adapter for structured test generation."""

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    OpenAIError,
    RateLimitError,
)

from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.llm import LlmRequest, LlmResponse
from ai_api_testing_agent.domain.models.testing import GeneratedTestCaseBatch


class OpenAiLlmProvider:
    """Map the provider SDK to provider-neutral domain contracts."""

    def __init__(self, api_key: str, model: str, timeout_seconds: float) -> None:
        self._model = model
        self._client = AsyncOpenAI(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=0,
        )

    async def generate_structured(self, request: LlmRequest) -> LlmResponse:
        """Request Pydantic structured output without exposing provider failures."""
        try:
            response = await self._client.responses.parse(
                model=self._model,
                instructions=request.system_prompt,
                input=request.user_prompt,
                text_format=GeneratedTestCaseBatch,
                max_output_tokens=max(256, request.max_output_bytes // 4),
            )
        except APITimeoutError as exc:
            raise AppError(
                code="llm_timeout",
                safe_message="The test-generation provider timed out.",
                status_code=503,
            ) from exc
        except RateLimitError as exc:
            raise AppError(
                code="llm_rate_limited",
                safe_message="The test-generation provider is temporarily rate limited.",
                status_code=503,
            ) from exc
        except (APIConnectionError, APIStatusError, OpenAIError) as exc:
            raise AppError(
                code="llm_unavailable",
                safe_message="The test-generation provider is unavailable.",
                status_code=503,
            ) from exc
        except Exception as exc:
            raise AppError(
                code="llm_unavailable",
                safe_message="The test-generation provider is unavailable.",
                status_code=503,
            ) from exc

        parsed = response.output_parsed
        if not isinstance(parsed, GeneratedTestCaseBatch):
            raise AppError(
                code="invalid_llm_output",
                safe_message="The test-generation provider returned invalid structured output.",
                status_code=502,
            )
        content = parsed.model_dump_json()
        return LlmResponse(content=content, provider_request_id=response.id)
