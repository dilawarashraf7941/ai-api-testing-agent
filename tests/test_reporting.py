"""Tests for canonical JSON and Markdown test-run reporting."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ai_api_testing_agent.api.dependencies import get_report_builder
from ai_api_testing_agent.domain.models.execution import ExecutionResult, ExecutionStatus
from ai_api_testing_agent.domain.models.http import HttpMethod
from ai_api_testing_agent.domain.models.reporting import (
    ReportRequest,
    ReportStatus,
    ReportTestInput,
)
from ai_api_testing_agent.domain.models.testing import ApiTestCase
from ai_api_testing_agent.domain.models.validation import (
    CheckResult,
    CheckStatus,
    ResponseValidationResult,
    ValidationStatus,
)
from ai_api_testing_agent.domain.policies.redaction_policy import REDACTED, RedactionPolicy
from ai_api_testing_agent.main import create_app
from ai_api_testing_agent.services.markdown_reporter import MarkdownReportRenderer
from ai_api_testing_agent.services.report_builder import ReportBuilder

STARTED = datetime(2026, 1, 1, tzinfo=UTC)


def _input(
    validation_status: ValidationStatus = ValidationStatus.PASSED,
    execution_status: ExecutionStatus = ExecutionStatus.PASSED_EXECUTION,
    *,
    test_id: str = "report-case",
    excerpt: str | None = '{"status":"ok"}',
    reason: str | None = None,
    headers: dict[str, str] | None = None,
) -> ReportTestInput:
    case = ApiTestCase(
        id=test_id,
        name="Report case",
        operation_reference="GET /health",
        operation_id="health",
        method=HttpMethod.GET,
        relative_path="/health",
        expected_status_codes=frozenset({200}),
        rationale="Tests reporting.",
    )
    execution = ExecutionResult(
        test_case_id=test_id,
        request_method=HttpMethod.GET,
        relative_path="/health",
        status=execution_status,
        status_code=200 if execution_status is ExecutionStatus.PASSED_EXECUTION else None,
        response_headers=headers or {},
        response_excerpt=excerpt,
        elapsed_seconds=0.25,
        classification="safe_error" if reason else None,
        reason=reason,
    )
    check = CheckResult(status=CheckStatus.PASSED, reason="Check passed.")
    validation = ResponseValidationResult(
        test_case_id=test_id,
        status=validation_status,
        status_result=check,
        content_type_result=check,
        schema_result=check,
        assertion_results=(),
        failure_reasons=(reason,) if reason else (),
        response_excerpt=excerpt,
    )
    return ReportTestInput(test_case=case, execution=execution, validation=validation)


def _request(*tests: ReportTestInput, target: str = "https://api.example.test/v1") -> ReportRequest:
    return ReportRequest(
        run_id="run-1",
        started_at=STARTED,
        completed_at=STARTED + timedelta(seconds=2.5),
        environment="test",
        openapi_version="3.1.0",
        endpoint_count=4,
        tested_operation_count=len(tests),
        skipped_operation_count=max(0, 4 - len(tests)),
        target_base_url=target,
        tests=tests,
    )


def _builder(secret: str | None = None, excerpt_limit: int = 4096) -> ReportBuilder:
    secrets = (secret,) if secret else ()
    return ReportBuilder(RedactionPolicy(secret_values=secrets), excerpt_limit)


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        ((_input(),), ReportStatus.PASS),
        ((_input(ValidationStatus.FAILED, reason="Status failed."),), ReportStatus.FAIL),
        ((_input(ValidationStatus.BLOCKED, ExecutionStatus.BLOCKED),), ReportStatus.BLOCKED),
        (
            (_input(ValidationStatus.VALIDATION_ERROR, ExecutionStatus.NETWORK_ERROR),),
            ReportStatus.ERROR,
        ),
        ((), ReportStatus.ERROR),
    ],
)
def test_deterministic_overall_status(
    items: tuple[ReportTestInput, ...], expected: ReportStatus
) -> None:
    assert _builder().build(_request(*items)).status is expected


def test_failure_precedes_blocked_but_errors_precede_failures() -> None:
    failed = _input(ValidationStatus.FAILED, reason="Failed.", test_id="failed")
    blocked = _input(ValidationStatus.BLOCKED, ExecutionStatus.BLOCKED, test_id="blocked")
    assert _builder().build(_request(failed, blocked)).status is ReportStatus.FAIL
    error = _input(ValidationStatus.VALIDATION_ERROR, ExecutionStatus.TIMEOUT, test_id="error")
    assert _builder().build(_request(failed, error)).status is ReportStatus.ERROR


def test_summary_counts_and_duration() -> None:
    report = _builder().build(
        _request(
            _input(test_id="passed"),
            _input(ValidationStatus.FAILED, test_id="failed"),
            _input(ValidationStatus.SKIPPED, test_id="skipped"),
        )
    )
    assert report.summary.model_dump() == {
        "total_tests": 3,
        "passed": 1,
        "failed": 1,
        "blocked": 0,
        "skipped": 1,
        "execution_errors": 0,
        "validation_errors": 0,
    }
    assert report.metadata.duration_seconds == 2.5


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("https://api.example.test/v1?token=secret", "https://api.example.test"),
        ("https://user:password@api.example.test:8443/v1", "https://api.example.test:8443"),
        ("not-a-url", "[INVALID TARGET]"),
    ],
)
def test_target_is_reduced_to_safe_origin(target: str, expected: str) -> None:
    assert _builder().build(_request(_input(), target=target)).target_origin == expected


def test_secrets_headers_excerpts_and_traces_are_sanitized() -> None:
    secret = "Bearer portfolio-secret"
    item = _input(
        excerpt=f"authorization={secret}",
        reason='Traceback (most recent call last):\n  File "private.py"',
        headers={"Authorization": secret, "Cookie": "session=hidden", "Set-Cookie": "hidden"},
    )
    report = _builder(secret, excerpt_limit=30).build(_request(item))
    serialized = report.model_dump_json()
    assert secret not in serialized
    assert "session=hidden" not in serialized
    assert "private.py" not in serialized
    assert REDACTED in serialized
    assert len(report.results[0].response_excerpt or "") <= 30


def test_markdown_is_rendered_from_canonical_model() -> None:
    report = _builder().build(
        _request(_input(ValidationStatus.FAILED, reason="Expected 200, received 404."))
    )
    markdown = MarkdownReportRenderer().render(report)
    assert "# API Test Run" in markdown
    assert "| Failed | 1 |" in markdown
    assert "Expected 200, received 404." in markdown
    assert "https://api.example.test" in markdown


def test_report_json_schema_is_strict() -> None:
    schema = _builder().build(_request(_input())).model_json_schema()
    assert schema["additionalProperties"] is False
    with pytest.raises(ValueError):
        ReportRequest.model_validate({"unexpected": True})


def test_report_endpoints_are_stateless_and_share_the_canonical_model() -> None:
    builder = _builder()
    app = create_app()
    app.dependency_overrides[get_report_builder] = lambda: builder
    payload: dict[str, Any] = _request(_input()).model_dump(mode="json")
    with TestClient(app) as client:
        json_response = client.post("/api/v1/test-runs/report", json=payload)
        markdown_response = client.post("/api/v1/test-runs/report.md", json=payload)
    assert json_response.status_code == 200
    assert json_response.json()["status"] == "PASS"
    assert json_response.json()["summary"]["total_tests"] == 1
    assert markdown_response.status_code == 200
    assert "Overall status: **PASS**" in markdown_response.text


def test_reporting_has_no_http_or_llm_boundary() -> None:
    builder = _builder()
    assert not hasattr(builder, "client")
    assert not hasattr(builder, "provider")
    assert builder.build(_request(_input())).status is ReportStatus.PASS
