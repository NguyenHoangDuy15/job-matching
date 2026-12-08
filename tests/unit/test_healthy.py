from fastapi.testclient import TestClient

from api.main import app


def test_health_returns_ok():
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_health_reports_versions():
    """S8: trước buổi UAT gọi /health là biết bản deploy đã có ranker / prompt mới chưa."""
    from explain.explainer import load_explain_config
    from ranking.components import load_ranker_config

    body = TestClient(app).get("/health").json()
    assert body["engine_version"] == load_ranker_config().version
    assert body["prompt_version"] == load_explain_config()["prompt_version"]
    assert body["release"]
