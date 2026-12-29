import json
from collections.abc import Mapping
from typing import Any, Protocol

from openai import APIConnectionError, APIStatusError

from app.models.contract import SourceContract

from .errors import AIProviderError, map_provider_error
from .models import AIAnalysis
from .prompt_builder import PromptBuilder
from .sanitizer import AISanitizer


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
    ) -> None:
        self._client = client
        self._sanitizer = sanitizer or AISanitizer()
        self._prompt_builder = prompt_builder or PromptBuilder()

    def analyze(self, contract: SourceContract) -> AIAnalysis:
        safe_contract = self._sanitizer.sanitize(contract)
        prompt = self._prompt_builder.build(safe_contract)
        try:
            response = self._client.complete(
                system_prompt=prompt.system,
                user_prompt=prompt.user,
            )
        except APIStatusError as error:
            raise map_provider_error(error.status_code) from error
        except APIConnectionError as error:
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
        return AIAnalysis.model_validate(response)
