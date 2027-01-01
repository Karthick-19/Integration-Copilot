import json
import logging
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError, APIStatusError

from ai import AIAnalyzer
from api.app import create_app
from application.pipeline import AnalysisPipeline


RECIPE_PATH = Path(__file__).parents[1] / "it_support.recipe.json"


class FakeCompletionClient:
    def __init__(self, response: str):
        self.response = response
        self.calls = 0
        self.system_prompt = ""
        self.user_prompt = ""

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        self.system_prompt = system_prompt
        self.user_prompt = user_prompt
        return self.response


class FailingCompletionClient:
    def __init__(
        self,
        error: Exception,
        provider_name: str = "test-provider",
    ):
        self.error = error
        self.provider_name = provider_name

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        raise self.error


def load_recipe() -> dict:
    return json.loads(RECIPE_PATH.read_text(encoding="utf-8"))


def create_test_client(pipeline: AnalysisPipeline | None = None) -> TestClient:
    return TestClient(create_app(pipeline))


def test_health_endpoint_returns_ok():
    response = create_test_client().get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_frontend_and_assets_are_served_by_fastapi():
    client = create_test_client()

    page = client.get("/")
    script = client.get("/static/app.js")
    stylesheet = client.get("/static/styles.css")
    mermaid = client.get("/static/vendor/mermaid.min.js")

    assert page.status_code == 200
    assert "Integration Copilot" in page.text
    assert 'id="download-markdown"' in page.text
    assert 'id="download-json"' in page.text
    assert 'src="/static/vendor/mermaid.min.js"' in page.text
    assert script.status_code == 200
    assert "fetch(\"/analyze\"" in script.text
    assert "latestResult.markdown" in script.text
    assert "JSON.stringify(latestResult" in script.text
    assert stylesheet.status_code == 200
    assert mermaid.status_code == 200


def test_analyze_endpoint_returns_documentation_for_valid_recipe():
    response = create_test_client().post(
        "/analyze",
        json={"recipe": load_recipe()},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["contract"]["integration"]["name"] == "IT support"
    assert body["documentation"]["title"] == "IT support"
    assert body["documentation"]["flow_diagram"].startswith("flowchart TD")
    assert "```mermaid" in body["markdown"]
    assert body["ai_status"] == "not_requested"
    assert body["analysis"] is None
    assert body["markdown"].startswith("# IT support\n")


def test_analyze_endpoint_rejects_malformed_recipe_json():
    response = create_test_client().post(
        "/analyze",
        content='{"recipe":',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422


def test_analyze_endpoint_rejects_missing_or_non_object_recipe():
    client = create_test_client()

    missing_recipe = client.post("/analyze", json={})
    non_object_recipe = client.post(
        "/analyze",
        json={"recipe": [], "include_ai": False},
    )

    assert missing_recipe.status_code == 422
    assert non_object_recipe.status_code == 422


def test_analyze_endpoint_returns_deterministic_docs_when_ai_is_disabled():
    fake_client = FakeCompletionClient('{"summary": "unused"}')
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(fake_client))

    response = create_test_client(pipeline).post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": False},
    )

    assert response.status_code == 200
    assert response.json()["ai_status"] == "not_requested"
    assert response.json()["analysis"] is None
    assert fake_client.calls == 0


def test_analyze_endpoint_reports_requested_but_unavailable_ai():
    response = create_test_client().post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": True},
    )

    assert response.status_code == 200
    assert response.json()["ai_status"] == "unavailable"
    assert response.json()["analysis"] is None
    assert "## 6. End-to-End Processing" in response.json()["markdown"]


def test_analyze_endpoint_returns_mocked_ai_analysis():
    fake_client = FakeCompletionClient(
        json.dumps(
            {
                "insights": [
                    {
                        "category": "Processing",
                        "severity": "INFO",
                        "summary": "Processes support requests.",
                        "source_node_ids": ["node-1"],
                    }
                ]
            }
        )
    )
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(fake_client))

    response = create_test_client(pipeline).post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": True},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ai_status"] == "completed"
    assert body["analysis"]["summary"] == ""
    assert body["analysis"]["insights"][0]["source_node_ids"] == ["node-1"]
    assert "## 15. Developer Insights" in body["markdown"]
    assert "Processes support requests." in body["markdown"]
    assert "Do not invent applications" in fake_client.system_prompt
    assert fake_client.calls == 1


def test_analyze_endpoint_keeps_deterministic_result_for_invalid_ai_citation():
    fake_client = FakeCompletionClient(
        json.dumps(
            {
                "insights": [
                    {
                        "category": "Processing",
                        "summary": "Unsupported citation.",
                        "source_node_ids": ["unknown-node"],
                    }
                ]
            }
        )
    )
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(fake_client))

    response = create_test_client(pipeline).post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": True},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ai_status"] == "invalid_response"
    assert body["analysis"] is None
    assert "source node IDs" in body["ai_error"]
    assert body["documentation"]["title"] == "IT support"
    assert "AI analysis was rejected" in body["markdown"]


def test_analyze_endpoint_propagates_ai_failure():
    fake_client = FakeCompletionClient('{"summary": ')
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(fake_client))

    with pytest.raises(json.JSONDecodeError):
        create_test_client(pipeline).post(
            "/analyze",
            json={"recipe": load_recipe(), "include_ai": True},
        )


@pytest.mark.parametrize(
    ("provider_status", "expected_status", "expected_detail"),
    [
        (
            413,
            502,
            "AI provider rejected the analysis request because its payload "
            "was too large. Retry with AI disabled to retrieve deterministic "
            "documentation, or use a smaller recipe to include AI analysis.",
        ),
        (
            400,
            502,
            "AI provider rejected the request. Check the configured model and "
            "request settings.",
        ),
        (
            401,
            502,
            "AI provider authentication failed. Check the configured API key "
            "and provider access.",
        ),
        (
            429,
            429,
            "AI provider quota or rate limit exceeded. Check your provider "
            "limits and billing.",
        ),
        (
            503,
            502,
            "AI provider is temporarily unavailable. Try again later.",
        ),
    ],
)
def test_analyze_endpoint_maps_provider_errors_without_exposing_details(
    provider_status,
    expected_status,
    expected_detail,
):
    request = httpx.Request("POST", "https://provider.invalid")
    response = httpx.Response(provider_status, request=request)
    provider_error = APIStatusError(
        "provider error containing secret-provider-detail",
        response=response,
        body={"error": "secret-provider-detail"},
    )
    pipeline = AnalysisPipeline(
        ai_analyzer=AIAnalyzer(FailingCompletionClient(provider_error))
    )

    result = create_test_client(pipeline).post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": True},
    )

    assert result.status_code == expected_status
    assert result.json()["detail"] == expected_detail
    assert "secret-provider-detail" not in result.text


def test_analyze_endpoint_maps_provider_connection_errors():
    request = httpx.Request("POST", "https://provider.invalid")
    provider_error = APIConnectionError(
        message="provider connection details",
        request=request,
    )
    pipeline = AnalysisPipeline(
        ai_analyzer=AIAnalyzer(FailingCompletionClient(provider_error))
    )

    result = create_test_client(pipeline).post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": True},
    )

    assert result.status_code == 502
    assert result.json()["detail"] == (
        "Unable to reach the AI provider. Check your connection and try again."
    )
    assert "provider connection details" not in result.text


def test_provider_diagnostics_log_only_safe_status_code_and_request_id(caplog):
    request = httpx.Request("POST", "https://provider.invalid")
    response = httpx.Response(
        413,
        request=request,
        headers={"x-request-id": "req_example_123"},
    )
    provider_error = APIStatusError(
        "provider error containing secret-provider-detail",
        response=response,
        body={
            "error": {
                "code": "rate_limit_exceeded",
                "message": "secret-recipe-content",
            }
        },
    )
    client = FailingCompletionClient(
        provider_error,
        provider_name="groq",
    )
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(client))

    with caplog.at_level(logging.WARNING, logger="ai.analyzer"):
        result = create_test_client(pipeline).post(
            "/analyze",
            json={"recipe": load_recipe(), "include_ai": True},
        )

    assert result.status_code == 502
    assert "provider=groq status=413 code=rate_limit_exceeded" in caplog.text
    assert "request_id=req_example_123" in caplog.text
    assert "secret-provider-detail" not in caplog.text
    assert "secret-recipe-content" not in caplog.text


def test_analyze_endpoint_keeps_unexpected_errors_generic():
    pipeline = AnalysisPipeline(
        ai_analyzer=AIAnalyzer(
            FailingCompletionClient(RuntimeError("internal provider details"))
        )
    )
    client = TestClient(create_app(pipeline), raise_server_exceptions=False)

    result = client.post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": True},
    )

    assert result.status_code == 500
    assert result.text == "Internal Server Error"
    assert "internal provider details" not in result.text


def test_analyze_endpoint_serializes_full_pipeline_result():
    response = create_test_client().post(
        "/analyze",
        json={"recipe": load_recipe()},
    )

    body = response.json()
    assert set(body) == {
        "contract",
        "documentation",
        "analysis",
        "markdown",
        "ai_status",
        "ai_error",
    }
    assert body["contract"]["contract_version"] == "1.0"
    assert body["documentation"]["trigger"]["provider"] == (
        "workato_api_platform"
    )
    assert len(body["documentation"]["responses"]) == 2


def test_sensitive_recipe_values_are_not_sent_to_ai_client():
    fake_client = FakeCompletionClient("{}")
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(fake_client))

    response = create_test_client(pipeline).post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": True},
    )

    assert response.status_code == 200
    assert "support@example.com" not in fake_client.user_prompt
    assert "example-spreadsheet-id" not in (
        fake_client.user_prompt
    )


def test_analyze_endpoint_rejects_invalid_include_ai_type():
    response = create_test_client().post(
        "/analyze",
        json={"recipe": load_recipe(), "include_ai": "yes"},
    )

    assert response.status_code == 422
