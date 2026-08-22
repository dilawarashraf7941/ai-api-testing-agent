"""Safe HTTP execution endpoint with server-owned policy."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from ai_api_testing_agent.api.dependencies import get_report_builder, get_test_executor
from ai_api_testing_agent.domain.models.execution import ExecutionRequest, ExecutionResponse
from ai_api_testing_agent.domain.models.reporting import CanonicalTestReport, ReportRequest
from ai_api_testing_agent.services.markdown_reporter import MarkdownReportRenderer
from ai_api_testing_agent.services.report_builder import ReportBuilder
from ai_api_testing_agent.services.test_executor import TestExecutor

router = APIRouter(prefix="/api/v1/test-runs", tags=["test-runs"])


@router.post("/execute", response_model=ExecutionResponse)
async def execute_test_run(
    request: ExecutionRequest,
    executor: Annotated[TestExecutor, Depends(get_test_executor)],
) -> ExecutionResponse:
    """Execute validated declarative tests without evaluating their assertions."""
    return await executor.execute(request.target_base_url, request.test_cases)


@router.post("/report", response_model=CanonicalTestReport)
def create_test_report(
    request: ReportRequest,
    builder: Annotated[ReportBuilder, Depends(get_report_builder)],
) -> CanonicalTestReport:
    """Transform existing results into the canonical report without external I/O."""
    return builder.build(request)


@router.post("/report.md", response_class=Response)
def create_markdown_test_report(
    request: ReportRequest,
    builder: Annotated[ReportBuilder, Depends(get_report_builder)],
) -> Response:
    """Render Markdown from the same canonical report model."""
    report = builder.build(request)
    return Response(
        content=MarkdownReportRenderer().render(report),
        media_type="text/markdown; charset=utf-8",
    )
