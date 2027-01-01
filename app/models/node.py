from typing import Any

from pydantic import BaseModel, Field

from .condition import Condition


class Node(BaseModel):
    id: str
    sequence: int
    type: str
    uuid: str | None = None
    coverage_reason: str | None = None
    provider: str | None = None
    operation: str | None = None
    source_operation: str | None = None
    label: str | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    condition: Condition | None = None
    formula: str | None = None
    children: list["Node"] = Field(default_factory=list)


Node.model_rebuild()