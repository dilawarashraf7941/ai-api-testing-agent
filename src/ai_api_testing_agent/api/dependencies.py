"""Dependency-injection boundaries for application services."""

from typing import Annotated

from fastapi import Depends

from ai_api_testing_agent.config.settings import Settings, get_settings
from ai_api_testing_agent.domain.policies.execution_policy import ExecutionPolicy
from ai_api_testing_agent.domain.policies.redaction_policy import RedactionPolicy
from ai_api_testing_agent.services.spec_parser import OpenApiInspector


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
