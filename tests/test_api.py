from __future__ import annotations

import io
import json

from fastapi.testclient import TestClient

from dasf.api import create_app


def test_health_samples_analyze_and_history(settings) -> None:
    app = create_app(settings)
    with TestClient(app) as client:
        landing = client.get("/")
        assert landing.status_code == 200
        assert "Dynamic Agentic Scout Framework" in landing.text
        assert "default-src 'self'" in landing.headers["content-security-policy"]
        assert client.get("/static/favicon.svg").status_code == 200
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["ai_configured"] is False
        assert health.json()["ai_model"] == "gpt-5.6-luna"
        assert health.json()["ai_reasoning_effort"] == "low"
        samples = client.get("/api/v1/samples").json()
        assert samples
        case = client.get(f"/api/v1/samples/{samples[0]['slug']}").json()
        analyzed = client.post("/api/v1/analyze", json=case)
        assert analyzed.status_code == 200, analyzed.text
        payload = analyzed.json()
        assert payload["execution_mode"] == "deterministic"
        assert payload["execution_trace"][-1]["stage"] == "complete"
        assert len(payload["consensus"]["tier_results"]) == 4
        assert client.get(f"/api/v1/runs/{payload['run_id']}").status_code == 200
        assert client.get("/api/v1/runs").json()

        streamed = client.post("/api/v1/analyze/stream?mode=deterministic", json=case)
        assert streamed.status_code == 200
        events = [json.loads(line) for line in streamed.text.splitlines() if line]
        assert events[0]["event"] == "progress"
        assert any(event.get("stage") == "agents" and event.get("status") == "running" for event in events)
        assert events[-1]["event"] == "result"
        assert events[-1]["result"]["execution_mode"] == "deterministic"

        unavailable = client.post("/api/v1/analyze?mode=ai-agents", json=case)
        assert unavailable.status_code == 503
        assert "OPENAI_API_KEY" in unavailable.json()["detail"]


def test_csv_ingestion_is_bounded(settings) -> None:
    app = create_app(settings)
    content = b"case_id,title,age_years,sex_at_birth,symptoms,heart_rate\ncsv-1,Demo,44,female,fatigue,78\n"
    with TestClient(app) as client:
        response = client.post("/api/v1/cases/from-csv", files={"file": ("cases.csv", io.BytesIO(content), "text/csv")})
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload[0]["case_id"] == "csv-1"
        assert payload[0]["observations"]["heart_rate"] == 78
