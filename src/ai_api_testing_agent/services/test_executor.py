"""Policy-controlled bounded execution of declarative API test data."""

import asyncio
import json
from time import perf_counter

import httpx

from ai_api_testing_agent.config.settings import Settings
from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.execution import (
    ExecutionResponse,
    ExecutionResult,
    ExecutionStatus,
)
from ai_api_testing_agent.domain.models.http import HttpRequest, HttpResponse
from ai_api_testing_agent.domain.models.testing import ApiTestCase
from ai_api_testing_agent.domain.policies.content_policy import contains_executable_content
from ai_api_testing_agent.domain.policies.execution_policy import ExecutionPolicy
from ai_api_testing_agent.domain.policies.header_policy import (
    sanitize_response_headers,
    validate_generated_headers,
)
from ai_api_testing_agent.integrations.http.base import HttpClient
from ai_api_testing_agent.integrations.http.client import ResponseTooLargeError
from ai_api_testing_agent.integrations.http.url_validator import SafeUrlBuilder


class TestExecutor:
    """Execute requests safely without deciding whether API assertions pass."""

    def __init__(
        self,
        client: HttpClient,
        url_builder: SafeUrlBuilder,
        policy: ExecutionPolicy,
        settings: Settings,
    ) -> None:
        self._client = client
        self._url_builder = url_builder
        self._policy = policy
        self._max_requests = settings.max_requests_per_run
        self._max_body_bytes = settings.http_max_request_body_bytes
        self._excerpt_bytes = settings.report_response_excerpt_bytes
        self._authorization = (
            settings.target_api_authorization.get_secret_value()
            if settings.target_api_authorization
            else None
        )
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_requests)

    async def execute(
        self, target_base_url: str, test_cases: tuple[ApiTestCase, ...]
    ) -> ExecutionResponse:
        tasks = [
            self._execute_one(target_base_url, test_case, index < self._max_requests)
            for index, test_case in enumerate(test_cases)
        ]
        results = tuple(await asyncio.gather(*tasks))
        return ExecutionResponse(result_count=len(results), results=results)

    async def _execute_one(
        self, target_base_url: str, test_case: ApiTestCase, within_budget: bool
    ) -> ExecutionResult:
        started = perf_counter()
        if not within_budget:
            return self._result(
                test_case,
                ExecutionStatus.BLOCKED,
                started,
                classification="request_limit_exceeded",
                reason="The configured request limit was reached.",
            )
        try:
            self._validate_method(test_case)
            headers = validate_generated_headers(test_case.headers)
            if self._authorization:
                headers["Authorization"] = self._authorization
            body_size = len(
                json.dumps(test_case.json_body, separators=(",", ":"), allow_nan=False).encode()
            )
            if body_size > self._max_body_bytes:
                return self._result(
                    test_case,
                    ExecutionStatus.INVALID_REQUEST,
                    started,
                    classification="request_body_too_large",
                    reason="The JSON request body exceeds the configured size limit.",
                )
            if contains_executable_content(test_case.json_body):
                return self._result(
                    test_case,
                    ExecutionStatus.INVALID_REQUEST,
                    started,
                    classification="executable_content_forbidden",
                    reason="The JSON request body contains forbidden content.",
                )
            async with self._semaphore:
                url = await self._url_builder.build_and_validate(target_base_url, test_case)
                response = await self._client.send(
                    HttpRequest(
                        method=test_case.method,
                        url=url,
                        headers=headers,
                        json_body=test_case.json_body,
                    )
                )
                redirect_result = await self._handle_redirect(test_case, response, url, started)
                if redirect_result:
                    return redirect_result
                return self._response_result(test_case, response)
        except (ValueError, TypeError):
            return self._result(
                test_case,
                ExecutionStatus.INVALID_REQUEST,
                started,
                classification="invalid_json_body",
                reason="The JSON request body is invalid.",
            )
        except AppError as exc:
            return self._result(
                test_case,
                ExecutionStatus.BLOCKED,
                started,
                classification=exc.code,
                reason=exc.safe_message,
            )
        except (TimeoutError, httpx.TimeoutException):
            return self._result(
                test_case,
                ExecutionStatus.TIMEOUT,
                started,
                classification="timeout",
                reason="The request timed out.",
            )
        except ResponseTooLargeError:
            return self._result(
                test_case,
                ExecutionStatus.FAILED_EXECUTION,
                started,
                classification="response_too_large",
                reason="The response exceeded the configured size limit.",
            )
        except (httpx.HTTPError, OSError):
            return self._result(
                test_case,
                ExecutionStatus.NETWORK_ERROR,
                started,
                classification="network_error",
                reason="The request failed at the network boundary.",
            )
        except Exception:
            return self._result(
                test_case,
                ExecutionStatus.FAILED_EXECUTION,
                started,
                classification="internal_execution_error",
                reason="The request could not be executed safely.",
            )

    def _validate_method(self, test_case: ApiTestCase) -> None:
        if test_case.method not in self._policy.allowed_http_methods:
            raise AppError(
                code="forbidden_http_method",
                safe_message="The request method is forbidden by server policy.",
            )

    async def _handle_redirect(
        self,
        test_case: ApiTestCase,
        response: HttpResponse,
        request_url: str,
        started: float,
    ) -> ExecutionResult | None:
        if response.status_code < 300 or response.status_code >= 400:
            return None
        location = response.headers.get("location")
        if location:
            try:
                await self._url_builder.validate_redirect(location, request_url)
            except AppError as exc:
                return self._result(
                    test_case,
                    ExecutionStatus.BLOCKED,
                    started,
                    status_code=response.status_code,
                    classification=exc.code,
                    reason=exc.safe_message,
                )
        return self._result(
            test_case,
            ExecutionStatus.BLOCKED,
            started,
            status_code=response.status_code,
            classification="redirects_disabled",
            reason="Redirect following is disabled.",
        )

    def _response_result(self, test_case: ApiTestCase, response: HttpResponse) -> ExecutionResult:
        excerpt = response.body[: self._excerpt_bytes].decode("utf-8", errors="replace")
        return ExecutionResult(
            test_case_id=test_case.id,
            request_method=test_case.method,
            relative_path=test_case.relative_path,
            status=ExecutionStatus.PASSED_EXECUTION,
            status_code=response.status_code,
            response_headers=sanitize_response_headers(response.headers),
            response_excerpt=excerpt,
            response_body=response.body,
            elapsed_seconds=response.elapsed_seconds,
        )

    @staticmethod
    def _result(
        test_case: ApiTestCase,
        status: ExecutionStatus,
        started: float,
        *,
        status_code: int | None = None,
        classification: str,
        reason: str,
    ) -> ExecutionResult:
        return ExecutionResult(
            test_case_id=test_case.id,
            request_method=test_case.method,
            relative_path=test_case.relative_path,
            status=status,
            status_code=status_code,
            elapsed_seconds=perf_counter() - started,
            classification=classification,
            reason=reason,
        )
