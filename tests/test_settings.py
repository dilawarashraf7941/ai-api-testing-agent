"""Configuration validation and policy-default tests."""

import pytest
from pydantic import ValidationError

from ai_api_testing_agent.config.settings import Settings
from ai_api_testing_agent.domain.models.http import HttpMethod
from ai_api_testing_agent.domain.policies.execution_policy import ExecutionPolicy


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("APP_PORT", "0"),
        ("LLM_TIMEOUT_SECONDS", "0"),
        ("HTTP_MAX_RESPONSE_BYTES", "0"),
        ("MAX_REQUESTS_PER_RUN", "0"),
        ("ALLOWED_HTTP_METHODS", "TRACE"),
    ],
)
def test_settings_reject_invalid_values(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


def test_security_defaults_are_restrictive() -> None:
    settings = Settings(_env_file=None)
    policy = ExecutionPolicy.from_settings(settings)

    assert policy.allow_private_networks is False
    assert policy.allow_state_changing_methods is False
    assert policy.allow_delete_method is False
    assert policy.max_redirects == 0
    assert policy.allowed_target_hosts == frozenset()
    assert policy.allowed_http_methods == {
        HttpMethod.GET,
        HttpMethod.HEAD,
        HttpMethod.OPTIONS,
    }


def test_delete_requires_separate_opt_in() -> None:
    with pytest.raises(ValidationError):
        ExecutionPolicy(allowed_http_methods=frozenset({HttpMethod.DELETE}))
