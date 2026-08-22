"""Build a canonical report without I/O or external service calls."""

import re
from urllib.parse import urlsplit

from ai_api_testing_agent import __version__
from ai_api_testing_agent.domain.models.execution import ExecutionStatus
from ai_api_testing_agent.domain.models.reporting import (
    CanonicalTestReport,
    ReportRequest,
    ReportRunMetadata,
    ReportStatus,
    ReportSummary,
    ReportTestInput,
    ReportTestResult,
    SpecificationReportSummary,
)
from ai_api_testing_agent.domain.models.validation import ValidationStatus
from ai_api_testing_agent.domain.policies.redaction_policy import RedactionPolicy

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TRACE_MARKERS = ("Traceback (most recent call last):", '  File "')
_EXECUTION_ERRORS = frozenset(
    {
        ExecutionStatus.FAILED_EXECUTION,
        ExecutionStatus.TIMEOUT,
        ExecutionStatus.NETWORK_ERROR,
        ExecutionStatus.INVALID_REQUEST,
    }
)


class ReportBuilder:
    """Pure deterministic transformation from existing results to one report model."""

    def __init__(self, redaction: RedactionPolicy, excerpt_limit: int) -> None:
        self._redaction = redaction
        self._excerpt_limit = excerpt_limit

    def build(self, request: ReportRequest) -> CanonicalTestReport:
        results = tuple(self._test_result(item) for item in request.tests)
        summary = self._summary(results)
        return CanonicalTestReport(
            metadata=ReportRunMetadata(
                run_id=request.run_id,
                started_at=request.started_at,
                completed_at=request.completed_at,
                duration_seconds=(request.completed_at - request.started_at).total_seconds(),
                environment=self._safe_text(request.environment),
                tool="AI API Testing Agent",
                version=__version__,
            ),
            specification=SpecificationReportSummary(
                openapi_version=request.openapi_version,
                endpoint_count=request.endpoint_count,
                tested_operation_count=request.tested_operation_count,
                skipped_operation_count=request.skipped_operation_count,
            ),
            target_origin=self._target_origin(request.target_base_url),
            status=self._overall_status(summary),
            summary=summary,
            results=results,
        )

    def _test_result(self, item: ReportTestInput) -> ReportTestResult:
        case = item.test_case
        execution = item.execution
        validation = item.validation
        reasons = tuple(self._safe_text(reason) for reason in validation.failure_reasons)
        if not reasons and execution.reason:
            reasons = (self._safe_text(execution.reason),)
        return ReportTestResult(
            test_case_id=case.id,
            test_name=self._safe_text(case.name),
            method=case.method,
            relative_path=self._safe_text(case.relative_path),
            execution_status=execution.status,
            validation_status=validation.status,
            expected_status_codes=tuple(sorted(case.expected_status_codes)),
            actual_status_code=execution.status_code,
            content_type_result=validation.content_type_result.model_copy(
                update={"reason": self._safe_text(validation.content_type_result.reason)}
            ),
            schema_result=validation.schema_result.model_copy(
                update={"reason": self._safe_text(validation.schema_result.reason)}
            ),
            assertion_results=tuple(
                result.model_copy(update={"reason": self._safe_text(result.reason)})
                for result in validation.assertion_results
            ),
            failure_reasons=reasons,
            safety_warnings=tuple(self._safe_text(value) for value in item.safety_warnings),
            response_excerpt=self._excerpt(validation.response_excerpt),
            elapsed_seconds=execution.elapsed_seconds,
        )

    @staticmethod
    def _summary(results: tuple[ReportTestResult, ...]) -> ReportSummary:
        return ReportSummary(
            total_tests=len(results),
            passed=sum(item.validation_status is ValidationStatus.PASSED for item in results),
            failed=sum(item.validation_status is ValidationStatus.FAILED for item in results),
            blocked=sum(item.validation_status is ValidationStatus.BLOCKED for item in results),
            skipped=sum(item.validation_status is ValidationStatus.SKIPPED for item in results),
            execution_errors=sum(item.execution_status in _EXECUTION_ERRORS for item in results),
            validation_errors=sum(
                item.validation_status is ValidationStatus.VALIDATION_ERROR for item in results
            ),
        )

    @staticmethod
    def _overall_status(summary: ReportSummary) -> ReportStatus:
        if summary.execution_errors or summary.validation_errors or summary.total_tests == 0:
            return ReportStatus.ERROR
        if summary.failed:
            return ReportStatus.FAIL
        if summary.blocked:
            return ReportStatus.BLOCKED
        return ReportStatus.PASS

    def _target_origin(self, value: str) -> str:
        try:
            parsed = urlsplit(value)
            if parsed.scheme.lower() not in {"http", "https"} or parsed.hostname is None:
                return "[INVALID TARGET]"
            hostname = parsed.hostname.lower()
            if ":" in hostname:
                hostname = f"[{hostname}]"
            port = f":{parsed.port}" if parsed.port is not None else ""
            return self._redaction.redact_text(f"{parsed.scheme.lower()}://{hostname}{port}")
        except ValueError:
            return "[INVALID TARGET]"

    def _excerpt(self, value: str | None) -> str | None:
        if value is None or self._excerpt_limit == 0:
            return None
        return self._safe_text(value)[: self._excerpt_limit]

    def _safe_text(self, value: str) -> str:
        if any(marker in value for marker in _TRACE_MARKERS):
            return "Internal details were omitted."
        return _CONTROL_CHARS.sub("", self._redaction.redact_text(value))
