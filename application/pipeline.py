from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from ai.analyzer import AIAnalyzer
from ai.models import AIAnalysis
from app.models.contract import SourceContract
from documentation.generator import DocumentationGenerator
from documentation.markdown_renderer import MarkdownRenderer
from documentation.sections import Documentation
from parsers.workato.recipe_parser import WorkatoRecipeParser


class PipelineResult(BaseModel):
    contract: SourceContract
    documentation: Documentation
    analysis: AIAnalysis | None = None
    markdown: str
    ai_status: Literal["not_requested", "unavailable", "completed"]


class AnalysisPipeline:
    """Orchestrate Workato parsing, deterministic docs, and optional AI."""

    def __init__(
        self,
        parser: WorkatoRecipeParser | None = None,
        documentation_generator: DocumentationGenerator | None = None,
        markdown_renderer: MarkdownRenderer | None = None,
        ai_analyzer: AIAnalyzer | None = None,
    ) -> None:
        self._parser = parser or WorkatoRecipeParser()
        self._documentation_generator = (
            documentation_generator or DocumentationGenerator()
        )
        self._markdown_renderer = markdown_renderer or MarkdownRenderer()
        self._ai_analyzer = ai_analyzer

    def analyze(
        self,
        raw_recipe: dict[str, Any],
        *,
        include_ai: bool = False,
    ) -> PipelineResult:
        contract = self._parser.parse(raw_recipe)
        return self._build_result(contract, include_ai=include_ai)

    def analyze_file(
        self,
        file_path: str | Path,
        *,
        include_ai: bool = False,
    ) -> PipelineResult:
        contract = self._parser.parse_file(file_path)
        return self._build_result(contract, include_ai=include_ai)

    def _build_result(
        self,
        contract: SourceContract,
        *,
        include_ai: bool,
    ) -> PipelineResult:
        documentation = self._documentation_generator.generate(contract)
        analysis = None

        if not include_ai:
            ai_status: Literal["not_requested", "unavailable", "completed"] = (
                "not_requested"
            )
        elif self._ai_analyzer is None:
            ai_status = "unavailable"
        else:
            analysis = self._ai_analyzer.analyze(contract)
            ai_status = "completed"

        markdown = self._markdown_renderer.render(
            documentation,
            analysis,
        )
        return PipelineResult(
            contract=contract,
            documentation=documentation,
            analysis=analysis,
            markdown=markdown,
            ai_status=ai_status,
        )
