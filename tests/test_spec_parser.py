"""Unit tests for deterministic OpenAPI ingestion."""

import json
from pathlib import Path
from typing import Any

import pytest

from ai_api_testing_agent.config.settings import Settings
from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.http import HttpMethod
from ai_api_testing_agent.services.spec_parser import OpenApiInspector, UploadedSpecification

FIXTURES = Path(__file__).parent / "fixtures" / "openapi"


def _inspector(**overrides: Any) -> OpenApiInspector:
    return OpenApiInspector(Settings(_env_file=None, **overrides))


def _upload(
    content: bytes, filename: str = "openapi.json", content_type: str = "application/json"
) -> UploadedSpecification:
    return UploadedSpecification(filename=filename, content_type=content_type, content=content)


def _json_document(**updates: Any) -> bytes:
    document: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {"title": "Test API", "version": "1.0.0"},
        "paths": {},
    }
    document.update(updates)
    return json.dumps(document).encode()


def test_parses_and_normalizes_json_31_fixture() -> None:
    result = _inspector().inspect(_upload((FIXTURES / "valid-3.1.json").read_bytes()))

    assert result.openapi_version == "3.1.0"
    assert result.format == "json"
    assert result.operation_count == 1
    operation = result.operations[0]
    assert operation.operation_id == "createWidget"
    assert operation.method is HttpMethod.POST
    assert operation.request_body is not None
    assert operation.request_body.content["application/json"] == {
        "type": "object",
        "properties": {"name": {"type": "string"}},
    }
    assert operation.responses[0].status_code == "201"
    assert operation.security == ()


def test_safely_parses_yaml_30_and_resolves_local_references() -> None:
    result = _inspector().inspect(
        _upload(
            (FIXTURES / "valid-3.0.yaml").read_bytes(),
            filename="openapi.yaml",
            content_type="application/yaml",
        )
    )

    operation = result.operations[0]
    assert result.openapi_version == "3.0.3"
    assert operation.path == "/pets/{petId}"
    assert [(item.name, item.location) for item in operation.parameters] == [
        ("petId", "path"),
        ("verbose", "query"),
    ]
    assert operation.responses[0].content["application/json"] == {
        "type": "object",
        "required": ["id", "name"],
        "properties": {"id": {"type": "string"}, "name": {"type": "string"}},
    }
    assert operation.security == ({"ApiKeyAuth": ()},)


@pytest.mark.parametrize(
    ("upload", "expected_code"),
    [
        (_upload(b""), "empty_file"),
        (_upload(b"{"), "invalid_openapi"),
        (
            _upload(
                (FIXTURES / "malformed.yaml").read_bytes(),
                "bad.yaml",
                "application/yaml",
            ),
            "invalid_openapi",
        ),
        (_upload(b"[]"), "invalid_openapi"),
        (_upload(_json_document(openapi="2.0")), "unsupported_openapi_version"),
        (_upload(_json_document(), "openapi.txt", "text/plain"), "unsupported_file_type"),
        (_upload(_json_document(), "openapi.json", "application/yaml"), "unsupported_file_type"),
    ],
)
def test_rejects_invalid_uploads(upload: UploadedSpecification, expected_code: str) -> None:
    with pytest.raises(AppError) as error:
        _inspector().inspect(upload)
    assert error.value.code == expected_code


def test_rejects_yaml_unsafe_tags_without_executing_them() -> None:
    upload = _upload(
        (FIXTURES / "malicious.yaml").read_bytes(), "malicious.yaml", "application/yaml"
    )
    with pytest.raises(AppError) as error:
        _inspector().inspect(upload)
    assert error.value.code == "invalid_openapi"


@pytest.mark.parametrize("reference", ["https://example.com/spec.yaml", "file:///tmp/spec.yaml"])
def test_rejects_non_local_references(reference: str) -> None:
    document = json.loads(_json_document())
    document["components"] = {"schemas": {"Unsafe": {"$ref": reference}}}
    with pytest.raises(AppError) as error:
        _inspector().inspect(_upload(json.dumps(document).encode()))
    assert error.value.code == "external_reference_forbidden"


def test_detects_circular_references() -> None:
    document = json.loads(_json_document())
    document["components"] = {
        "schemas": {
            "A": {"$ref": "#/components/schemas/B"},
            "B": {"$ref": "#/components/schemas/A"},
        }
    }
    with pytest.raises(AppError) as error:
        _inspector().inspect(_upload(json.dumps(document).encode()))
    assert error.value.code == "circular_reference"


def test_enforces_reference_depth_limit() -> None:
    document = json.loads(_json_document())
    document["components"] = {
        "schemas": {
            "A": {"$ref": "#/components/schemas/B"},
            "B": {"$ref": "#/components/schemas/C"},
            "C": {"type": "string"},
        }
    }
    with pytest.raises(AppError) as error:
        _inspector(max_openapi_ref_depth=1).inspect(_upload(json.dumps(document).encode()))
    assert error.value.code == "reference_depth_exceeded"


def test_enforces_file_size_limit() -> None:
    with pytest.raises(AppError) as error:
        _inspector(max_openapi_file_bytes=10).inspect(_upload(_json_document()))
    assert error.value.code == "file_too_large"
    assert error.value.status_code == 413


def test_rejects_excessively_complex_document() -> None:
    content = _json_document(components={"schemas": {f"S{i}": {} for i in range(101)}})
    with pytest.raises(AppError) as error:
        _inspector(max_openapi_document_nodes=100).inspect(_upload(content))
    assert error.value.code == "document_too_complex"


@pytest.mark.parametrize(
    "paths",
    [
        {"users": {"get": {"responses": {"200": {"description": "ok"}}}}},
        {"/users": {"connect": {"responses": {"200": {"description": "ok"}}}}},
        {"/users": {"get": []}},
    ],
)
def test_rejects_invalid_paths_and_operation_methods(paths: object) -> None:
    with pytest.raises(AppError) as error:
        _inspector().inspect(_upload(_json_document(paths=paths)))
    assert error.value.code == "invalid_openapi"


def test_rejects_unexpected_yaml_data_type() -> None:
    content = b"openapi: 3.0.3\ninfo: {title: Test, version: 1.0}\npaths: {}\nextra: 2026-01-01\n"
    with pytest.raises(AppError) as error:
        _inspector().inspect(_upload(content, "openapi.yaml", "application/yaml"))
    assert error.value.code == "invalid_openapi"
