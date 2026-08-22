"""LLM provider interface only."""

from typing import Protocol

from ai_api_testing_agent.domain.models.llm import LlmRequest, LlmResponse


class LlmProvider(Protocol):
    """Provider-neutral structured-generation boundary for a later phase."""

    async def generate_structured(self, request: LlmRequest) -> LlmResponse:
        """Return untrusted structured content for strict downstream validation."""
        ...
