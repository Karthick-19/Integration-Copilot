from typing import Any

from openai import OpenAI

from ai.models import AIAnalysis

REQUEST_TIMEOUT_SECONDS = 60.0


class OpenAICompletionClient:
    """Adapt the OpenAI Responses API to the provider-neutral client contract."""

    provider_name = "openai"

    def __init__(self, *, api_key: str, model: str) -> None:
        if not api_key.strip():
            raise ValueError("An OpenAI API key is required")
        if not model.strip():
            raise ValueError("An OpenAI model name is required")

        self._client = OpenAI(
            api_key=api_key,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        self._model = model

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> dict[str, Any]:
        response = self._client.responses.parse(
            model=self._model,
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            text_format=AIAnalysis,
            store=False,
        )
        analysis = response.output_parsed
        if analysis is None:
            raise ValueError(
                "OpenAI response did not contain a parsed AI analysis"
            )
        return analysis.model_dump(mode="json")
