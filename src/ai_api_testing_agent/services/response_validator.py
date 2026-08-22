"""Deterministic, bounded validation of an already captured HTTP response."""

import json
import re
from copy import deepcopy
from typing import Any

import regex  # type: ignore[import-untyped]
from jsonschema import Draft4Validator, Draft202012Validator  # type: ignore[import-untyped]
from jsonschema.exceptions import SchemaError, ValidationError  # type: ignore[import-untyped]

from ai_api_testing_agent.domain.models.execution import ExecutionResult, ExecutionStatus
from ai_api_testing_agent.domain.models.http import ApiOperation, OpenApiResponse
from ai_api_testing_agent.domain.models.testing import (
    ApiTestCase,
    FieldExistsAssertion,
    FieldType,
    FieldTypeAssertion,
    NumericMaxAssertion,
    NumericMinAssertion,
    StatusEqualsAssertion,
    StringPatternAssertion,
    TestAssertion,
)
from ai_api_testing_agent.domain.models.validation import (
    AssertionValidationResult,
    CheckResult,
    CheckStatus,
    ResponseValidationResult,
    ValidationStatus,
)

_PATH_TOKEN = re.compile(r"\.([A-Za-z_][A-Za-z0-9_-]*)|\[(0|[1-9]\d*)\]")
_JSON_MEDIA = re.compile(r"^application/(?:[A-Za-z0-9!#$&^_.+-]+\+)?json$")
_UNSAFE_PATTERN = re.compile(r"\\[1-9]|\(\?[=!<]|\(\?P|\([^)]*[+*][^)]*\)[+*{]")
_UNSUPPORTED_SCHEMA_KEYS = frozenset(
    {
        "$dynamicRef",
        "$recursiveRef",
        "contentEncoding",
        "contentMediaType",
        "contentSchema",
        "dependentSchemas",
        "discriminator",
        "if",
        "then",
        "else",
        "pattern",
        "patternProperties",
        "propertyNames",
        "unevaluatedItems",
        "unevaluatedProperties",
        "xml",
    }
)


class ResponseValidator:
    """Apply fixed rules without network access, LLM calls, or executable expressions."""

    def validate(
        self,
        test_case: ApiTestCase,
        execution: ExecutionResult,
        operation: ApiOperation,
        openapi_version: str,
    ) -> ResponseValidationResult:
        if execution.status is not ExecutionStatus.PASSED_EXECUTION:
            status = (
                ValidationStatus.BLOCKED
                if execution.status is ExecutionStatus.BLOCKED
                else ValidationStatus.VALIDATION_ERROR
            )
            skipped = CheckResult(status=CheckStatus.SKIPPED, reason="No response was available.")
            return ResponseValidationResult(
                test_case_id=test_case.id,
                status=status,
                status_result=skipped,
                content_type_result=skipped,
                schema_result=skipped,
                assertion_results=(),
                failure_reasons=(execution.reason or "Response execution did not complete.",),
                response_excerpt=execution.response_excerpt,
            )

        status_result = self._status(test_case, execution)
        response_spec = self._response_spec(operation, execution.status_code)
        schema, json_expected = self._json_schema(response_spec)
        json_expected = json_expected or any(
            not isinstance(assertion, StatusEqualsAssertion) for assertion in test_case.assertions
        )
        content_result, document = self._content(execution, json_expected)
        schema_result = self._schema(schema, document, content_result, openapi_version)
        assertion_results = tuple(
            self._assertion(assertion, execution.status_code, document, content_result)
            for assertion in test_case.assertions
        )
        checks = (status_result, content_result, schema_result, *assertion_results)
        failures = tuple(check.reason for check in checks if check.status is CheckStatus.FAILED)
        outcome = ValidationStatus.FAILED if failures else ValidationStatus.PASSED
        return ResponseValidationResult(
            test_case_id=test_case.id,
            status=outcome,
            status_result=status_result,
            content_type_result=content_result,
            schema_result=schema_result,
            assertion_results=assertion_results,
            failure_reasons=failures,
            response_excerpt=execution.response_excerpt,
        )

    @staticmethod
    def _status(test_case: ApiTestCase, execution: ExecutionResult) -> CheckResult:
        if execution.status_code in test_case.expected_status_codes:
            return CheckResult(status=CheckStatus.PASSED, reason="HTTP status was expected.")
        return CheckResult(status=CheckStatus.FAILED, reason="HTTP status was not expected.")

    @staticmethod
    def _response_spec(operation: ApiOperation, status_code: int | None) -> OpenApiResponse | None:
        if status_code is None:
            return None
        exact = str(status_code)
        wildcard = f"{exact[0]}XX"
        for wanted in (exact, wildcard, "default"):
            match = next((item for item in operation.responses if item.status_code == wanted), None)
            if match is not None:
                return match
        return None

    @staticmethod
    def _json_schema(response: OpenApiResponse | None) -> tuple[dict[str, Any] | None, bool]:
        if response is None:
            return None, False
        for media_type, schema in response.content.items():
            if _JSON_MEDIA.fullmatch(media_type.lower().split(";", 1)[0].strip()):
                return schema, True
        return None, False

    @staticmethod
    def _content(execution: ExecutionResult, expected: bool) -> tuple[CheckResult, Any]:
        if not expected:
            return CheckResult(
                status=CheckStatus.SKIPPED, reason="JSON content was not expected."
            ), None
        content_type = (
            next(
                (
                    value
                    for key, value in execution.response_headers.items()
                    if key.lower() == "content-type"
                ),
                "",
            )
            .split(";", 1)[0]
            .strip()
            .lower()
        )
        if not _JSON_MEDIA.fullmatch(content_type):
            return CheckResult(
                status=CheckStatus.FAILED, reason="Expected a JSON Content-Type."
            ), None
        try:
            return (
                CheckResult(
                    status=CheckStatus.PASSED, reason="JSON Content-Type and body are valid."
                ),
                json.loads(execution.response_body),
            )
        except (UnicodeDecodeError, json.JSONDecodeError):
            return CheckResult(
                status=CheckStatus.FAILED, reason="Response body is malformed JSON."
            ), None

    def _schema(
        self, schema: dict[str, Any] | None, document: Any, content: CheckResult, version: str
    ) -> CheckResult:
        if schema is None:
            return CheckResult(
                status=CheckStatus.UNAVAILABLE, reason="No JSON response schema is available."
            )
        if content.status is not CheckStatus.PASSED:
            return CheckResult(
                status=CheckStatus.SKIPPED, reason="Schema validation requires valid JSON."
            )
        unsupported = self._unsupported_schema_keyword(schema)
        if unsupported:
            return CheckResult(
                status=CheckStatus.SKIPPED,
                reason=f"Schema keyword '{unsupported}' is not supported safely.",
            )
        try:
            if version.startswith("3.0"):
                adapted = self._adapt_openapi_30(deepcopy(schema))
                Draft4Validator.check_schema(adapted)
                Draft4Validator(adapted).validate(document)
            elif version.startswith("3.1"):
                Draft202012Validator.check_schema(schema)
                Draft202012Validator(schema).validate(document)
            else:
                return CheckResult(
                    status=CheckStatus.SKIPPED, reason="OpenAPI version is unsupported."
                )
        except ValidationError:
            return CheckResult(
                status=CheckStatus.FAILED, reason="Response does not match its schema."
            )
        except (SchemaError, RecursionError, TypeError, ValueError):
            return CheckResult(
                status=CheckStatus.SKIPPED, reason="Response schema is malformed or unsafe."
            )
        return CheckResult(status=CheckStatus.PASSED, reason="Response matches its schema.")

    @staticmethod
    def _unsupported_schema_keyword(schema: dict[str, Any]) -> str | None:
        stack: list[Any] = [schema]
        visited = 0
        while stack:
            current = stack.pop()
            visited += 1
            if visited > 10_000:
                return "schema-complexity-limit"
            if isinstance(current, dict):
                for key, value in current.items():
                    if isinstance(key, str) and (key in _UNSUPPORTED_SCHEMA_KEYS or key == "$ref"):
                        return key
                    stack.append(value)
            elif isinstance(current, list):
                stack.extend(current)
        return None

    @staticmethod
    def _adapt_openapi_30(schema: dict[str, Any]) -> dict[str, Any]:
        stack: list[Any] = [schema]
        while stack:
            current = stack.pop()
            if isinstance(current, dict):
                if current.pop("nullable", False):
                    declared = current.get("type")
                    if isinstance(declared, str):
                        current["type"] = [declared, "null"]
                stack.extend(current.values())
            elif isinstance(current, list):
                stack.extend(current)
        return schema

    def _assertion(
        self,
        assertion: TestAssertion,
        status_code: int | None,
        document: Any,
        content: CheckResult,
    ) -> AssertionValidationResult:
        kind = assertion.type
        path = getattr(assertion, "path", None)
        if isinstance(assertion, StatusEqualsAssertion):
            passed = status_code == assertion.expected
            return self._assertion_result(kind, passed, "Status equality", path)
        assert path is not None
        if content.status is not CheckStatus.PASSED:
            return AssertionValidationResult(
                assertion_type=kind,
                path=path,
                status=CheckStatus.FAILED,
                reason="Assertion requires a valid JSON response.",
            )
        found, value = self._resolve_path(document, path)
        if isinstance(assertion, FieldExistsAssertion):
            return self._assertion_result(kind, found, "Field existence", path)
        if not found:
            return self._assertion_result(kind, False, "JSON path existence", path)
        if isinstance(assertion, FieldTypeAssertion):
            passed = self._matches_type(value, assertion.expected)
        elif isinstance(assertion, NumericMinAssertion):
            passed = self._is_number(value) and value >= assertion.minimum
        elif isinstance(assertion, NumericMaxAssertion):
            passed = self._is_number(value) and value <= assertion.maximum
        elif isinstance(assertion, StringPatternAssertion):
            passed = self._safe_pattern(assertion.pattern, value)
        else:
            passed = False
        return self._assertion_result(kind, passed, f"Assertion '{kind}'", path)

    @staticmethod
    def _assertion_result(
        kind: str, passed: bool, label: str, path: str | None
    ) -> AssertionValidationResult:
        return AssertionValidationResult(
            assertion_type=kind,
            path=path,
            status=CheckStatus.PASSED if passed else CheckStatus.FAILED,
            reason=f"{label} {'passed' if passed else 'failed'}.",
        )

    @staticmethod
    def _resolve_path(document: Any, path: str) -> tuple[bool, Any]:
        current = document
        for match in _PATH_TOKEN.finditer(path[1:]):
            key, index = match.groups()
            if key is not None and isinstance(current, dict) and key in current:
                current = current[key]
            elif index is not None and isinstance(current, list) and int(index) < len(current):
                current = current[int(index)]
            else:
                return False, None
        return True, current

    @staticmethod
    def _is_number(value: Any) -> bool:
        return isinstance(value, int | float) and not isinstance(value, bool)

    @classmethod
    def _matches_type(cls, value: Any, expected: FieldType) -> bool:
        if expected is FieldType.STRING:
            return isinstance(value, str)
        if expected is FieldType.NUMBER:
            return cls._is_number(value)
        if expected is FieldType.INTEGER:
            return isinstance(value, int) and not isinstance(value, bool)
        if expected is FieldType.BOOLEAN:
            return isinstance(value, bool)
        if expected is FieldType.OBJECT:
            return isinstance(value, dict)
        if expected is FieldType.ARRAY:
            return isinstance(value, list)
        return value is None

    @staticmethod
    def _safe_pattern(pattern: str, value: Any) -> bool:
        if not isinstance(value, str) or len(pattern) > 256 or _UNSAFE_PATTERN.search(pattern):
            return False
        try:
            return regex.search(pattern, value, timeout=0.01) is not None
        except (regex.error, TimeoutError):
            return False
