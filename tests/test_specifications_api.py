"""Inspection endpoint and safe-error tests."""

from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response
from pytest import MonkeyPatch

from ai_api_testing_agent.main import create_app

FIXTURES = Path(__file__).parent / "fixtures" / "openapi"


def _inspect_file(filename: str, content: bytes, content_type: str) -> Response:
    with TestClient(create_app()) as client:
        return client.request(
            "GET",
            "/api/v1/specs/inspect",
            files={"file": (filename, content, content_type)},
        )


def test_inspection_endpoint_returns_normalized_fixture() -> None:
    response = _inspect_file(
        "openapi.yaml", (FIXTURES / "valid-3.0.yaml").read_bytes(), "application/yaml"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["operation_count"] == 1
    assert body["operations"][0]["operation_id"] == "getPet"
    assert body["operations"][0]["method"] == "GET"


def test_inspection_endpoint_returns_safe_error() -> None:
    malicious_detail = "do-not-reflect-this-upload-content"
    response = _inspect_file(
        "openapi.json", b'{"openapi": ' + malicious_detail.encode(), "application/json"
    )

    assert response.status_code == 400
    assert response.json() == {
        "code": "invalid_openapi",
        "message": "The uploaded OpenAPI document is malformed.",
    }
    assert malicious_detail not in response.text


def test_inspection_endpoint_rejects_oversized_upload(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_OPENAPI_FILE_BYTES", "10")
    response = _inspect_file("openapi.json", b"x" * 11, "application/json")

    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"
