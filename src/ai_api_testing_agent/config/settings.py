"""Validated environment-based application settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ai_api_testing_agent.domain.models.http import HttpMethod


class Settings(BaseSettings):
    """Central configuration loaded only from environment and an optional local .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_host: str = Field(default="127.0.0.1", min_length=1)
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    llm_provider: str = Field(default="openai", min_length=1, max_length=100)
    llm_api_key: SecretStr | None = None
    llm_model: str | None = Field(default=None, max_length=200)
    llm_timeout_seconds: float = Field(default=30, gt=0, le=300)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_max_prompt_chars: int = Field(default=50_000, ge=1_000, le=100_000)
    llm_max_response_bytes: int = Field(default=100_000, ge=1_000, le=1_000_000)

    http_connect_timeout_seconds: float = Field(default=5, gt=0, le=120)
    http_read_timeout_seconds: float = Field(default=15, gt=0, le=300)
    http_write_timeout_seconds: float = Field(default=15, gt=0, le=300)
    http_pool_timeout_seconds: float = Field(default=5, gt=0, le=120)
    http_max_response_bytes: int = Field(default=1_048_576, ge=1, le=10_485_760)
    http_max_request_body_bytes: int = Field(default=1_048_576, ge=1, le=10_485_760)
    http_max_redirects: int = Field(default=0, ge=0, le=5)
    target_api_authorization: SecretStr | None = None

    max_openapi_file_bytes: int = Field(default=2_097_152, ge=1, le=10_485_760)
    max_openapi_ref_depth: int = Field(default=20, ge=1, le=100)
    max_openapi_document_nodes: int = Field(default=50_000, ge=100, le=1_000_000)
    max_endpoints_per_spec: int = Field(default=100, ge=1, le=1_000)
    max_tests_per_operation: int = Field(default=5, ge=1, le=20)
    max_tests_per_run: int = Field(default=100, ge=1, le=1_000)
    max_requests_per_run: int = Field(default=100, ge=1, le=1_000)
    max_concurrent_requests: int = Field(default=5, ge=1, le=50)

    allow_private_networks: bool = False
    allowed_target_hosts: str = ""
    allowed_http_methods: str = "GET,HEAD,OPTIONS"
    allow_state_changing_methods: bool = False
    allow_delete_method: bool = False

    enable_ai_failure_explanations: bool = True
    report_response_excerpt_bytes: int = Field(default=4096, ge=0, le=65_536)

    @field_validator("app_host", "llm_provider")
    @classmethod
    def reject_blank_strings(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("allowed_http_methods")
    @classmethod
    def validate_http_methods(cls, value: str) -> str:
        methods = [item.strip().upper() for item in value.split(",") if item.strip()]
        if not methods:
            raise ValueError("at least one HTTP method is required")
        try:
            parsed = [HttpMethod(method) for method in methods]
        except ValueError as exc:
            raise ValueError("contains an unsupported HTTP method") from exc
        if len(parsed) != len(set(parsed)):
            raise ValueError("contains duplicate HTTP methods")
        if {HttpMethod.TRACE, HttpMethod.CONNECT} & set(parsed):
            raise ValueError("TRACE and CONNECT are never permitted for execution")
        return ",".join(method.value for method in parsed)

    @property
    def allowed_http_method_set(self) -> frozenset[HttpMethod]:
        return frozenset(HttpMethod(value) for value in self.allowed_http_methods.split(","))

    @property
    def allowed_target_host_set(self) -> frozenset[str]:
        return frozenset(
            host.strip().lower() for host in self.allowed_target_hosts.split(",") if host.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide validated settings object."""
    return Settings()
