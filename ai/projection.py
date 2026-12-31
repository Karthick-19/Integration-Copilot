from .errors import AIProviderError
from .models import AISafeContract

MAX_AI_CONTRACT_CHARS = 24_000
_TRIM_ORDER = (
    "data_flows",
    "dependencies",
    "responses",
    "error_handling",
    "business_rules",
    "processing_steps",
    "inputs",
)


class AIProjection:
    """Reduce sanitized facts to a bounded, explicitly partial AI input."""

    def __init__(
        self,
        max_contract_chars: int = MAX_AI_CONTRACT_CHARS,
    ) -> None:
        if max_contract_chars <= 0:
            raise ValueError("max_contract_chars must be greater than zero")
        self._max_contract_chars = max_contract_chars

    def project(self, contract: AISafeContract) -> AISafeContract:
        projected = contract.model_copy(deep=True)
        omitted_items = dict(projected.omitted_items)

        while len(projected.model_dump_json()) > self._max_contract_chars:
            for section in _TRIM_ORDER:
                entries = getattr(projected, section)
                if not entries:
                    continue

                kept_count = len(entries) // 2
                omitted_items[section] = (
                    omitted_items.get(section, 0) + len(entries) - kept_count
                )
                projected = projected.model_copy(
                    update={
                        section: entries[:kept_count],
                        "omitted_items": omitted_items,
                    }
                )
                break
            else:
                if projected.integration_description is not None:
                    omitted_items["integration_description"] = 1
                    projected = projected.model_copy(
                        update={
                            "integration_description": None,
                            "omitted_items": omitted_items,
                        }
                    )
                else:
                    raise AIProviderError(
                        status_code=502,
                        message=(
                            "AI analysis input exceeds the configured size "
                            "budget. Retry with AI disabled to retrieve "
                            "deterministic documentation, or use a smaller "
                            "recipe to include AI analysis."
                        ),
                    )

        return projected
