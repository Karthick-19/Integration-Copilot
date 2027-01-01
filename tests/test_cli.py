import json
from pathlib import Path

import pytest

from ai import AIAnalyzer
from ai.errors import AIProviderError
from application.pipeline import AnalysisPipeline
from cli.main import main


RECIPE_PATH = Path(__file__).parents[1] / "it_support.recipe.json"


class FakeCompletionClient:
    def __init__(self, response: str):
        self.response = response
        self.calls = 0
        self.received_prompts: tuple[str, str] | None = None

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        self.received_prompts = (system_prompt, user_prompt)
        return self.response


class FailingCompletionClient:
    def __init__(self):
        self.received_prompts: tuple[str, str] | None = None

    def complete(self, *, system_prompt: str, user_prompt: str) -> str:
        self.received_prompts = (system_prompt, user_prompt)
        raise RuntimeError("pipeline failure")


def test_cli_analyzes_recipe_and_prints_markdown(capsys):
    exit_code = main(["analyze", str(RECIPE_PATH)])
    output = capsys.readouterr()

    assert exit_code == 0
    assert output.out.startswith("# IT support\n")
    assert "## 7. Business Rules" in output.out
    assert output.err == ""


def test_cli_reports_missing_recipe_file(capsys, tmp_path):
    missing_recipe = tmp_path / "missing.json"

    exit_code = main(["analyze", str(missing_recipe)])
    output = capsys.readouterr()

    assert exit_code == 2
    assert "recipe file not found" in output.err
    assert output.out == ""


def test_cli_reports_invalid_recipe_json(capsys, tmp_path):
    recipe = tmp_path / "invalid.json"
    recipe.write_text("{", encoding="utf-8")

    exit_code = main(["analyze", str(recipe)])
    output = capsys.readouterr()

    assert exit_code == 2
    assert "invalid JSON in recipe" in output.err


def test_cli_ai_flag_uses_deterministic_mode_when_unavailable(
    capsys,
    monkeypatch,
):
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    exit_code = main(["analyze", str(RECIPE_PATH), "--ai"])
    output = capsys.readouterr()

    assert exit_code == 0
    assert output.out.startswith("# IT support\n")
    assert "AI was requested but is unavailable" in output.err


def test_cli_ai_flag_includes_mocked_analysis(capsys):
    client = FakeCompletionClient(
        json.dumps(
            {
                "insights": [
                    {
                        "category": "Processing",
                        "summary": "Receives IT support requests.",
                        "source_node_ids": ["node-1"],
                    }
                ]
            }
        )
    )
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(client))

    exit_code = main(
        ["analyze", str(RECIPE_PATH), "--ai"],
        pipeline=pipeline,
    )
    output = capsys.readouterr()

    assert exit_code == 0
    assert "## 15. Developer Insights" in output.out
    assert "Receives IT support requests." in output.out
    assert client.calls == 1


def test_cli_writes_markdown_output_file(tmp_path, capsys):
    output_file = tmp_path / "docs.md"

    exit_code = main(
        [
            "analyze",
            str(RECIPE_PATH),
            "--output",
            str(output_file),
        ]
    )

    assert exit_code == 0
    assert output_file.read_text(encoding="utf-8").startswith("# IT support\n")
    assert "Wrote markdown output" in capsys.readouterr().out


def test_cli_writes_json_to_stdout(capsys):
    exit_code = main(
        ["analyze", str(RECIPE_PATH), "--format", "json"]
    )
    output = capsys.readouterr()

    assert exit_code == 0
    result = json.loads(output.out)
    assert result["contract"]["integration"]["name"] == "IT support"
    assert result["documentation"]["title"] == "IT support"
    assert result["ai_status"] == "not_requested"


def test_cli_writes_json_output_file(tmp_path):
    output_file = tmp_path / "result.json"

    exit_code = main(
        [
            "analyze",
            str(RECIPE_PATH),
            "--format",
            "json",
            "--output",
            str(output_file),
        ]
    )

    assert exit_code == 0
    assert json.loads(output_file.read_text(encoding="utf-8"))[
        "documentation"
    ]["title"] == "IT support"


def test_cli_propagates_unexpected_pipeline_errors():
    client = FailingCompletionClient()
    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(client))

    with pytest.raises(RuntimeError, match="pipeline failure"):
        main(
            ["analyze", str(RECIPE_PATH), "--ai"],
            pipeline=pipeline,
        )
    assert client.received_prompts is not None


def test_cli_reports_provider_errors_without_traceback(capsys):
    class ProviderFailureClient:
        def complete(self, *, system_prompt: str, user_prompt: str) -> str:
            raise AIProviderError(
                status_code=429,
                message="AI provider quota or rate limit exceeded.",
            )

    pipeline = AnalysisPipeline(ai_analyzer=AIAnalyzer(ProviderFailureClient()))

    exit_code = main(
        ["analyze", str(RECIPE_PATH), "--ai"],
        pipeline=pipeline,
    )
    output = capsys.readouterr()

    assert exit_code == 1
    assert output.out == ""
    assert output.err == (
        "Error: AI provider quota or rate limit exceeded.\n"
    )


def test_cli_refuses_to_overwrite_recipe_file(capsys):
    exit_code = main(
        [
            "analyze",
            str(RECIPE_PATH),
            "--output",
            str(RECIPE_PATH),
        ]
    )

    assert exit_code == 2
    assert "must not overwrite" in capsys.readouterr().err
