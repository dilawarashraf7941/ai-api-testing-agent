"""Secret handling tests."""

import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ai_api_testing_agent.api.error_handlers import register_error_handlers
from ai_api_testing_agent.config.logging import SecretRedactionFilter
from ai_api_testing_agent.domain.policies.redaction_policy import RedactionPolicy


def test_logging_filter_redacts_secret(caplog: object) -> None:
    secret = "portfolio-test-secret"
    logger = logging.getLogger("secret-test")
    logger.addFilter(SecretRedactionFilter([secret]))

    with caplog.at_level(logging.INFO, logger="secret-test"):  # type: ignore[attr-defined]
        logger.info("provider key=%s", secret)

    assert secret not in caplog.text  # type: ignore[attr-defined]
    assert "[REDACTED]" in caplog.text  # type: ignore[attr-defined]


def test_redaction_policy_does_not_serialize_secrets() -> None:
    secret = "portfolio-test-secret"
    policy = RedactionPolicy(secret_values=(SecretStr(secret),))

    assert secret not in policy.model_dump_json()
    assert policy.redact_text(f"token={secret}") == "token=[REDACTED]"


def test_unexpected_error_response_is_safe() -> None:
    secret = "internal-secret-that-must-not-leak"
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/failure")
    async def fail() -> None:
        raise RuntimeError(secret)

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/failure")

    assert response.status_code == 500
    assert response.json() == {
        "code": "internal_error",
        "message": "An unexpected error occurred.",
    }
    assert secret not in response.text
