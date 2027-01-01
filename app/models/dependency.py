from typing import Literal

from pydantic import BaseModel, Field


class Dependency(BaseModel):
    type: str
    name: str
    category: Literal["external", "platform"] = "external"
    provider: str | None = None
    reference: str | None = None
    source_node_ids: list[str] = Field(default_factory=list)