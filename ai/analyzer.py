import json
import logging
import re
from collections.abc import Mapping
from typing import Any, Protocol

from openai import APIConnectionError, APIStatusError

from app.models.contract import SourceContract

from .errors import (
    AIProviderError,
    AIResponseValidationError,
    map_provider_error,
)
from .models import AIAnalysis
from .prompt_builder import PromptBuilder
from .projection import AIProjection
from .sanitizer import AISanitizer

logger = logging.getLogger(__name__)
_SAFE_DIAGNOSTIC_VALUE = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")


class CompletionClient(Protocol):
    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> str | Mapping[str, Any]:
        """Return the model response without interpreting or repairing it."""
        ...


class AIAnalyzer:
    """Run an injected model client on sanitized facts and validate its JSON."""

    def __init__(
        self,
        client: CompletionClient,
        sanitizer: AISanitizer | None = None,
        prompt_builder: PromptBuilder | None = None,
        projection: AIProjection | None = None,
    ) -> None:
        self._client = client
        self._sanitizer = sanitizer or AISanitizer()
        self._prompt_builder = prompt_builder or PromptBuilder()
        self._projection = projection or AIProjection()

    def analyze(self, contract: SourceContract) -> AIAnalysis:
        safe_contract = self._sanitizer.sanitize(contract)
        projected_contract = self._projection.project(safe_contract)
        prompt = self._prompt_builder.build(projected_contract)
        try:
            response = self._client.complete(
                system_prompt=prompt.system,
                user_prompt=prompt.user,
            )
        except APIStatusError as error:
            logger.warning(
                "AI provider HTTP error: provider=%s status=%s code=%s "
                "request_id=%s",
                self._diagnostic_provider_name(),
                error.status_code,
                self._diagnostic_error_code(error),
                self._safe_diagnostic_value(error.request_id),
            )
            raise map_provider_error(error.status_code) from error
        except APIConnectionError as error:
            logger.warning(
                "AI provider connection error: provider=%s",
                self._diagnostic_provider_name(),
            )
            raise AIProviderError(
                status_code=502,
                message=(
                    "Unable to reach the AI provider. Check your connection "
                    "and try again."
                ),
            ) from error
        if isinstance(response, str):
            response = json.loads(response)
        if not isinstance(response, Mapping):
            raise TypeError("AI client response must be a JSON object")
        analysis = AIAnalysis.model_validate(response)
        uncited_fields = [
            "summary",
            "business_purpose",
            "processing_explanation",
            "complex_logic_explanation",
            "business_rule_explanations",
            "risks",
            "operational_considerations",
            "recommendations",
        ]
        if any(getattr(analysis, field) for field in uncited_fields):
            raise AIResponseValidationError(
                "AI factual claims must be returned as source-cited insights."
            )
        known_node_ids = self._known_node_ids(projected_contract)
        for insight in analysis.insights:
            if not insight.source_node_ids or not set(
                insight.source_node_ids
            ).issubset(known_node_ids):
                raise AIResponseValidationError(
                    "AI insight must reference source node IDs present in "
                    "the sanitized contract."
                )
        return analysis

    @classmethod
    def _known_node_ids(cls, contract: Any) -> set[str]:
        result: set[str] = set()

        def visit(steps: list[Any]) -> None:
            for step in steps:
                if step.source_node_id:
                    result.add(step.source_node_id)
                visit(step.children)

        visit(contract.processing_steps)
        result.update(
            rule.source_node_id
            for rule in contract.business_rules
            if rule.source_node_id
        )
        result.update(
            node_id
            for flow in contract.data_flows
            for node_id in flow.source_node_ids
            if node_id
        )
        result.update(
            node_id
            for error in contract.error_handling
            for node_id in error.source_node_ids
            if node_id
        )
        result.update(
            response.source_node_id
            for response in contract.responses
            if response.source_node_id
        )
        return result

    def _diagnostic_provider_name(self) -> str:
        provider_name = getattr(
            self._client,
            "provider_name",
            type(self._client).__name__,
        )
        return self._safe_diagnostic_value(provider_name)

    @classmethod
    def _diagnostic_error_code(cls, error: APIStatusError) -> str:
        body = error.body
        if not isinstance(body, Mapping):
            return "unavailable"
        details = body.get("error", body)
        if not isinstance(details, Mapping):
            return "unavailable"
        return cls._safe_diagnostic_value(details.get("code"))

    @staticmethod
    def _safe_diagnostic_value(value: object) -> str:
        if (
            isinstance(value, str)
            and _SAFE_DIAGNOSTIC_VALUE.fullmatch(value)
        ):
            return value
        return "unavailable"
