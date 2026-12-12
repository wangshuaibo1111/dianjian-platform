"""Service vision endpoint guard tests."""

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

TOKEN = "test-service-token"


def test_service_vision_requires_service_token(monkeypatch):
    monkeypatch.setattr(settings, "rag_service_token", TOKEN)
    client = TestClient(app)
    response = client.post(
        "/api/service/vision/describe",
        json={"question": "分析图片", "images": ["data:image/png;base64,AAAA"]},
    )
    assert response.status_code == 403


def test_service_vision_rejects_too_many_images(monkeypatch):
    monkeypatch.setattr(settings, "rag_service_token", TOKEN)
    client = TestClient(app)
    response = client.post(
        "/api/service/vision/describe",
        headers={"X-Service-Token": TOKEN},
        json={"images": ["a", "b", "c"]},
    )
    assert response.status_code == 422
