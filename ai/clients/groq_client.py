from openai import OpenAI

REQUEST_TIMEOUT_SECONDS = 60.0


class GroqCompletionClient:
    """Adapt Groq's OpenAI-compatible Chat Completions API."""

    provider_name = "groq"
    BASE_URL = "https://api.groq.com/openai/v1"

    def __init__(self, *, api_key: str, model: str) -> None:
        if not api_key.strip():
            raise ValueError("A Groq API key is required")
        if not model.strip():
            raise ValueError("A Groq model name is required")

        self._client = OpenAI(
            api_key=api_key,
            base_url=self.BASE_URL,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        self._model = model

    def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        if content is None:
            raise ValueError("Groq response did not contain analysis content")
        return content
