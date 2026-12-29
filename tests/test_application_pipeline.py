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
    assert "## Business Rules" in result.markdown
    assert "## Dependencies" in result.markdown
    assert "### 200 — Success" in result.markdown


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
    assert "## Processing Flow" in result.markdown
    assert "## AI Analysis" not in result.markdown


def test_pipeline_with_mocked_ai_appends_analysis():
    client = FakeCompletionClient(
        json.dumps(
            {
                "summary": "Receives and processes IT support requests.",
                "risks": ["The contract does not define a retry limit."],
            }
        )
    )
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(client))

    result = pipeline.analyze_file(RECIPE_PATH, include_ai=True)

    assert client.calls == 1
    assert result.ai_status == "completed"
    assert result.analysis is not None
    assert result.analysis.summary == (
        "Receives and processes IT support requests."
    )
    assert "## AI Analysis" in result.markdown
    assert "The contract does not define a retry limit." in result.markdown
    assert "support@example.com" not in client.user_prompt


def test_pipeline_does_not_call_configured_ai_unless_requested():
    client = FakeCompletionClient('{"summary": "unused"}')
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
