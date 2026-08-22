"""Application startup and health tests."""

from fastapi.testclient import TestClient

from ai_api_testing_agent.main import create_app


def test_application_starts() -> None:
    app = create_app()
    assert app.title == "AI API Testing Agent"


def test_health_returns_ok() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
