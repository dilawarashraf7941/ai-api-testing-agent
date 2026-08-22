"""OpenAPI specification inspection endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from ai_api_testing_agent.api.dependencies import get_openapi_inspector
from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.openapi import SpecificationInspection
from ai_api_testing_agent.services.spec_parser import OpenApiInspector, UploadedSpecification

router = APIRouter(prefix="/api/v1/specs", tags=["specifications"])


@router.get("/inspect", response_model=SpecificationInspection)
async def inspect_specification(
    file: Annotated[UploadFile, File(description="OpenAPI .json, .yaml, or .yml file")],
    inspector: Annotated[OpenApiInspector, Depends(get_openapi_inspector)],
) -> SpecificationInspection:
    """Validate and normalize an untrusted OpenAPI upload without external I/O."""
    if not file.filename:
        raise AppError(code="invalid_filename", safe_message="An upload filename is required.")
    content = await file.read(inspector.max_file_bytes + 1)
    return inspector.inspect(
        UploadedSpecification(
            filename=file.filename,
            content_type=file.content_type,
            content=content,
        )
    )
