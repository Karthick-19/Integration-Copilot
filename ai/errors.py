class AIProviderError(RuntimeError):
    def __init__(self, *, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class AIResponseValidationError(ValueError):
    """Raised when AI output fails source-citation requirements."""


def map_provider_error(status_code: int) -> AIProviderError:
    if status_code == 401 or status_code == 403:
        return AIProviderError(
            status_code=502,
            message=(
                "AI provider authentication failed. Check the configured API "
                "key and provider access."
            ),
        )
    if status_code == 400:
        return AIProviderError(
            status_code=502,
            message=(
                "AI provider rejected the request. Check the configured model "
                "and request settings."
            ),
        )
    if status_code == 413:
        return AIProviderError(
            status_code=502,
            message=(
                "AI provider rejected the analysis request because its "
                "payload was too large. Retry with AI disabled to retrieve "
                "deterministic documentation, or use a smaller recipe to "
                "include AI analysis."
            ),
        )
    if status_code == 429:
        return AIProviderError(
            status_code=429,
            message=(
                "AI provider quota or rate limit exceeded. Check your provider "
                "limits and billing."
            ),
        )
    if status_code >= 500:
        return AIProviderError(
            status_code=502,
            message="AI provider is temporarily unavailable. Try again later.",
        )
    return AIProviderError(
        status_code=502,
        message="AI provider request failed. Check provider configuration.",
    )
