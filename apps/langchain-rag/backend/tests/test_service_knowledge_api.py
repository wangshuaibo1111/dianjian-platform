"""Service knowledge admin API guard tests."""

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

TOKEN = "test-service-token"


def test_service_knowledge_requires_service_token(monkeypatch):
    monkeypatch.setattr(settings, "rag_service_token", TOKEN)
    client = TestClient(app)
    assert client.get("/api/service/knowledge/documents").status_code == 403
    assert (
        client.get(
            "/api/service/knowledge/documents",
            headers={"X-Service-Token": "wrong"},
        ).status_code
        == 403
    )


def test_service_knowledge_fails_closed_without_token(monkeypatch):
    monkeypatch.setattr(settings, "rag_service_token", "")
    client = TestClient(app)
    response = client.get(
        "/api/service/knowledge/documents",
        headers={"X-Service-Token": "anything"},
    )
    assert response.status_code == 503
