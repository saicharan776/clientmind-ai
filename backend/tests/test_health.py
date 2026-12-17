from fastapi.testclient import TestClient

from app.main import app
from app.core.config import get_settings

client = TestClient(app)


def test_health_endpoint_returns_ok() -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_name"] == "ClientMind AI"
    assert "timestamp" in payload


def test_readiness_endpoint_reports_unconfigured_integrations_safely() -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] in {"ready", "degraded"}
    assert set(payload["integrations"].keys()) == {"supabase", "groq", "hindsight"}
    assert payload["groq_model"] == get_settings().GROQ_MODEL
