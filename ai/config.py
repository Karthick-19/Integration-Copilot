import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from ai.analyzer import AIAnalyzer
from ai.clients.groq_client import GroqCompletionClient
from ai.clients.openai_client import OpenAICompletionClient


@dataclass(frozen=True)
class AISettings:
    provider: str | None
    model: str | None
    api_key: str | None = field(repr=False)

    @classmethod
    def from_env(
        cls,
        environment: Mapping[str, str] | None = None,
    ) -> "AISettings":
        values = os.environ if environment is None else environment
        provider = values.get("AI_PROVIDER", "").strip().lower() or None
        provider_model_variable = {
            "openai": "OPENAI_MODEL",
            "groq": "GROQ_MODEL",
        }.get(provider)
        provider_key_variable = {
            "openai": "OPENAI_API_KEY",
            "groq": "GROQ_API_KEY",
        }.get(provider)
        model = (
            values.get("AI_MODEL", "").strip()
            or (
                values.get(provider_model_variable, "").strip()
                if provider_model_variable is not None
                else ""
            )
            or None
        )
        api_key = (
            values.get(provider_key_variable, "").strip() or None
            if provider_key_variable is not None
            else None
        )
        return cls(
            provider=provider,
            model=model,
            api_key=api_key,
        )

    def create_analyzer(self) -> AIAnalyzer | None:
        if self.provider is None:
            return None
        if self.provider not in {"openai", "groq"}:
            raise ValueError(f"Unsupported AI provider: {self.provider}")
        if self.api_key is None:
            return None
        if self.model is None:
            model_variable = (
                "OPENAI_MODEL" if self.provider == "openai" else "GROQ_MODEL"
            )
            provider_name = "OpenAI" if self.provider == "openai" else "Groq"
            raise ValueError(
                f"AI_MODEL or {model_variable} is required when "
                f"{provider_name} is enabled"
            )

        if self.provider == "groq":
            client = GroqCompletionClient(
                api_key=self.api_key,
                model=self.model,
            )
        else:
            client = OpenAICompletionClient(
                api_key=self.api_key,
                model=self.model,
            )
        return AIAnalyzer(client)
