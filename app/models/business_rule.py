from typing import Any

from pydantic import BaseModel, Field, model_validator


class BusinessRule(BaseModel):
    id: str
    condition: str
    actions: list[str] = Field(default_factory=list)
    source_node_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_action(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value

        data = dict(value)
        legacy_action = data.pop("action", None)
        if "actions" not in data and legacy_action is not None:
            data["actions"] = [legacy_action]
        return data

    @property
    def action(self) -> str:
        """Return a legacy single-string view of the grouped actions."""
        return ", ".join(self.actions)