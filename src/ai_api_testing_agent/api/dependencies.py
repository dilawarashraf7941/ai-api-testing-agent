"""Dependency-injection boundaries for application services."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends

from ai_api_testing_agent.config.settings import Settings, get_settings
from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.policies.execution_policy import ExecutionPolicy
from ai_api_testing_agent.domain.policies.redaction_policy import RedactionPolicy
from ai_api_testing_agent.integrations.http.base import HttpClient
from ai_api_testing_agent.integrations.http.client import SafeHttpxClient
from ai_api_testing_agent.integrations.http.url_validator import (
    HostResolver,
    SafeUrlBuilder,
    SystemHostResolver,
    UrlSecurityPolicy,
)
from ai_api_testing_agent.integrations.llm.base import LlmProvider
from ai_api_testing_agent.integrations.llm.openai_provider import OpenAiLlmProvider
from ai_api_testing_agent.services.report_builder import ReportBuilder
from ai_api_testing_agent.services.spec_parser import OpenApiInspector
from ai_api_testing_agent.services.test_executor import TestExecutor
from ai_api_testing_agent.services.test_generator import TestCaseGenerator


def get_execution_policy(settings: Annotated[Settings, Depends(get_settings)]) -> ExecutionPolicy:
    """Build the immutable execution policy from validated settings."""
    return ExecutionPolicy.from_settings(settings)


def get_redaction_policy(settings: Annotated[Settings, Depends(get_settings)]) -> RedactionPolicy:
    """Build the redaction policy without exposing configured secret values."""
    secrets = []
    if settings.llm_api_key:
        secrets.append(settings.llm_api_key.get_secret_value())
    if settings.target_api_authorization:
        secrets.append(settings.target_api_authorization.get_secret_value())
    return RedactionPolicy(secret_values=secrets)


def get_report_builder(
    redaction: Annotated[RedactionPolicy, Depends(get_redaction_policy)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReportBuilder:
    """Compose stateless reporting with the central redaction policy."""
    return ReportBuilder(redaction, settings.report_response_excerpt_bytes)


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


def get_host_resolver() -> HostResolver:
    """Return the system DNS boundary; tests replace it with deterministic fakes."""
    return SystemHostResolver()


def get_safe_url_builder(
    resolver: Annotated[HostResolver, Depends(get_host_resolver)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SafeUrlBuilder:
    """Build URL security from server-owned configuration only."""
    return SafeUrlBuilder(
        resolver=resolver,
        policy=UrlSecurityPolicy(
            app_env=settings.app_env,
            allow_private_networks=settings.allow_private_networks,
            allowed_target_hosts=settings.allowed_target_host_set,
        ),
    )


async def get_http_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncIterator[HttpClient]:
    """Yield and reliably close the production safe HTTP transport."""
    client = SafeHttpxClient(settings)
    try:
        yield client
    finally:
        await client.aclose()


def get_test_executor(
    client: Annotated[HttpClient, Depends(get_http_client)],
    url_builder: Annotated[SafeUrlBuilder, Depends(get_safe_url_builder)],
    policy: Annotated[ExecutionPolicy, Depends(get_execution_policy)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TestExecutor:
    """Compose the bounded executor from independently testable boundaries."""
    return TestExecutor(client=client, url_builder=url_builder, policy=policy, settings=settings)
