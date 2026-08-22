"""Dependency-injection boundaries for application services."""

from typing import Annotated

from fastapi import Depends

from ai_api_testing_agent.config.settings import Settings, get_settings
from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.policies.execution_policy import ExecutionPolicy
from ai_api_testing_agent.domain.policies.redaction_policy import RedactionPolicy
from ai_api_testing_agent.integrations.llm.base import LlmProvider
from ai_api_testing_agent.integrations.llm.openai_provider import OpenAiLlmProvider
from ai_api_testing_agent.services.spec_parser import OpenApiInspector
from ai_api_testing_agent.services.test_generator import TestCaseGenerator


def get_execution_policy(settings: Annotated[Settings, Depends(get_settings)]) -> ExecutionPolicy:
    """Build the immutable execution policy from validated settings."""
    return ExecutionPolicy.from_settings(settings)


def get_redaction_policy(settings: Annotated[Settings, Depends(get_settings)]) -> RedactionPolicy:
    """Build the redaction policy without exposing configured secret values."""
    secrets = [settings.llm_api_key.get_secret_value()] if settings.llm_api_key else []
    return RedactionPolicy(secret_values=secrets)


def get_openapi_inspector(settings: Annotated[Settings, Depends(get_settings)]) -> OpenApiInspector:
    """Build the bounded OpenAPI inspection service."""
    return OpenApiInspector(settings)


def get_llm_provider(settings: Annotated[Settings, Depends(get_settings)]) -> LlmProvider:
    """Build the configured provider without exposing credentials."""
    if settings.llm_provider.lower() != "openai":
        raise AppError(
            code="invalid_llm_configuration",
            safe_message="The configured LLM provider is not supported.",
            status_code=503,
        )
    if settings.llm_api_key is None or not settings.llm_api_key.get_secret_value():
        raise AppError(
            code="missing_llm_configuration",
            safe_message="LLM configuration is required for test generation.",
            status_code=503,
        )
    if settings.llm_model is None or not settings.llm_model.strip():
        raise AppError(
            code="missing_llm_configuration",
            safe_message="LLM configuration is required for test generation.",
            status_code=503,
        )
    return OpenAiLlmProvider(
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model.strip(),
        timeout_seconds=settings.llm_timeout_seconds,
    )


def get_test_case_generator(
    provider: Annotated[LlmProvider, Depends(get_llm_provider)],
    policy: Annotated[ExecutionPolicy, Depends(get_execution_policy)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TestCaseGenerator:
    """Compose bounded test generation from provider-neutral dependencies."""
    return TestCaseGenerator(provider=provider, policy=policy, settings=settings)
