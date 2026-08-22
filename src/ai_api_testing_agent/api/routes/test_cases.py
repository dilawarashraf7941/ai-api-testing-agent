"""Structured AI test-generation endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from ai_api_testing_agent.api.dependencies import get_openapi_inspector, get_test_case_generator
from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.testing import TestGenerationResponse
from ai_api_testing_agent.services.spec_parser import OpenApiInspector, UploadedSpecification
from ai_api_testing_agent.services.test_generator import TestCaseGenerator

router = APIRouter(prefix="/api/v1/test-cases", tags=["test-cases"])


@router.post("/generate", response_model=TestGenerationResponse)
async def generate_test_cases(
    file: Annotated[UploadFile, File(description="OpenAPI .json, .yaml, or .yml file")],
    inspector: Annotated[OpenApiInspector, Depends(get_openapi_inspector)],
    generator: Annotated[TestCaseGenerator, Depends(get_test_case_generator)],
) -> TestGenerationResponse:
    """Generate validated declarative test data without executing any request."""
    if not file.filename:
        raise AppError(code="invalid_filename", safe_message="An upload filename is required.")
    content = await file.read(inspector.max_file_bytes + 1)
    inspection = inspector.inspect(
        UploadedSpecification(
            filename=file.filename,
            content_type=file.content_type,
            content=content,
        )
    )
    return await generator.generate(inspection.operations)
