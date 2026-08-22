"""Immutable execution policy with restrictive defaults."""

from typing import TYPE_CHECKING, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai_api_testing_agent.domain.models.http import HttpMethod

if TYPE_CHECKING:
    from ai_api_testing_agent.config.settings import Settings


class ExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allow_private_networks: bool = False
    allowed_target_hosts: frozenset[str] = frozenset()
    allowed_http_methods: frozenset[HttpMethod] = frozenset(
        {HttpMethod.GET, HttpMethod.HEAD, HttpMethod.OPTIONS}
    )
    allow_state_changing_methods: bool = False
    allow_delete_method: bool = False
    max_requests_per_run: int = Field(default=100, ge=1, le=1000)
    max_concurrent_requests: int = Field(default=5, ge=1, le=50)
    max_redirects: int = Field(default=0, ge=0, le=5)

    @model_validator(mode="after")
    def enforce_method_gates(self) -> Self:
        state_changing = {HttpMethod.POST, HttpMethod.PUT, HttpMethod.PATCH}
        if {HttpMethod.TRACE, HttpMethod.CONNECT} & self.allowed_http_methods:
            raise ValueError("TRACE and CONNECT are never permitted for execution")
        if not self.allow_state_changing_methods and self.allowed_http_methods & state_changing:
            raise ValueError("state-changing methods require explicit opt-in")
        if HttpMethod.DELETE in self.allowed_http_methods and not self.allow_delete_method:
            raise ValueError("DELETE requires explicit opt-in")
        return self

    @classmethod
    def from_settings(cls, settings: "Settings") -> Self:
        return cls(
            allow_private_networks=settings.allow_private_networks,
            allowed_target_hosts=settings.allowed_target_host_set,
            allowed_http_methods=settings.allowed_http_method_set,
            allow_state_changing_methods=settings.allow_state_changing_methods,
            allow_delete_method=settings.allow_delete_method,
            max_requests_per_run=settings.max_requests_per_run,
            max_concurrent_requests=settings.max_concurrent_requests,
            max_redirects=settings.http_max_redirects,
        )
