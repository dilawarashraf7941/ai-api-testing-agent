"""Safe HTTP execution endpoint with server-owned policy."""

from typing import Annotated

from fastapi import APIRouter, Depends

from ai_api_testing_agent.api.dependencies import get_test_executor
from ai_api_testing_agent.domain.models.execution import ExecutionRequest, ExecutionResponse
from ai_api_testing_agent.services.test_executor import TestExecutor

router = APIRouter(prefix="/api/v1/test-runs", tags=["test-runs"])


@router.post("/execute", response_model=ExecutionResponse)
async def execute_test_run(
    request: ExecutionRequest,
    executor: Annotated[TestExecutor, Depends(get_test_executor)],
) -> ExecutionResponse:
    """Execute validated declarative tests without evaluating their assertions."""
    return await executor.execute(request.target_base_url, request.test_cases)
