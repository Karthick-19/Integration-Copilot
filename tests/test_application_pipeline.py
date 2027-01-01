import json
from pathlib import Path

import pytest

from ai import AIAnalyzer
from application import AnalysisPipeline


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


def test_end_to_end_file_pipeline_generates_markdown():
    result = AnalysisPipeline().analyze_file(RECIPE_PATH)

    assert result.contract.integration.name == "IT support"
    assert result.documentation.title == "IT support"
    assert result.ai_status == "not_requested"
    assert result.analysis is None
    assert "# IT support" in result.markdown
    assert "## 7. Business Rules" in result.markdown
    assert "## 9. Dependencies" in result.markdown
    assert "### HTTP 200 — Success" in result.markdown


def test_pipeline_accepts_loaded_recipe_json():
    raw_recipe = json.loads(RECIPE_PATH.read_text(encoding="utf-8"))

    result = AnalysisPipeline().analyze(raw_recipe)

    assert result.contract.integration.name == "IT support"
    assert result.markdown.startswith("# IT support\n")


def test_pipeline_without_configured_ai_returns_deterministic_docs():
    result = AnalysisPipeline().analyze_file(
        RECIPE_PATH,
        include_ai=True,
    )

    assert result.ai_status == "unavailable"
    assert result.analysis is None
    assert "## 6. End-to-End Processing" in result.markdown
    assert "## 15. Developer Insights" in result.markdown


def test_pipeline_with_mocked_ai_appends_analysis():
    client = FakeCompletionClient(
        json.dumps(
            {
                "insights": [
                    {
                        "category": "Processing",
                        "severity": "INFO",
                        "summary": "Receives and processes IT support requests.",
                        "source_node_ids": ["node-1"],
                    }
                ]
            }
        )
    )
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(client))

    result = pipeline.analyze_file(RECIPE_PATH, include_ai=True)

    assert client.calls == 1
    assert result.ai_status == "completed"
    assert result.analysis is not None
    assert result.analysis.summary == ""
    assert result.analysis.insights[0].source_node_ids == ["node-1"]
    assert "## 15. Developer Insights" in result.markdown
    assert "Receives and processes IT support requests." in result.markdown
    assert "support@example.com" not in client.user_prompt


def test_pipeline_falls_back_when_ai_returns_unknown_citation():
    client = FakeCompletionClient(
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
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(client))

    result = pipeline.analyze_file(RECIPE_PATH, include_ai=True)

    assert result.ai_status == "invalid_response"
    assert result.ai_error is not None
    assert "source node IDs" in result.ai_error
    assert result.analysis is None
    assert result.documentation.title == "IT support"
    assert "AI analysis was rejected" in result.markdown


def test_pipeline_does_not_call_configured_ai_unless_requested():
    client = FakeCompletionClient('{"insights": []}')
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(client))

    result = pipeline.analyze_file(RECIPE_PATH)

    assert client.calls == 0
    assert result.ai_status == "not_requested"
    assert result.analysis is None


def test_pipeline_propagates_ai_validation_errors():
    client = FakeCompletionClient('{"summary": ')
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(client))

    with pytest.raises(json.JSONDecodeError):
        pipeline.analyze_file(RECIPE_PATH, include_ai=True)


def test_pipeline_propagates_parser_errors():
    with pytest.raises(TypeError, match="raw_recipe must be a dictionary"):
        AnalysisPipeline().analyze([])  # type: ignore[arg-type]


def test_pipeline_propagates_malformed_recipe_file(tmp_path):
    malformed_recipe = tmp_path / "recipe.json"
    malformed_recipe.write_text("{", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        AnalysisPipeline().analyze_file(malformed_recipe)


def test_pipeline_result_serializes_for_future_api_use():
    result = AnalysisPipeline().analyze_file(RECIPE_PATH)

    serialized = result.model_dump(mode="json")

    assert serialized["contract"]["integration"]["name"] == "IT support"
    assert serialized["documentation"]["title"] == "IT support"
    assert serialized["analysis"] is None
    assert serialized["ai_status"] == "not_requested"
    assert serialized["ai_error"] is None
