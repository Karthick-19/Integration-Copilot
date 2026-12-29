from typing import Any

from pydantic import BaseModel, Field


class Response(BaseModel):
    status_code: int
    type: str
    body: dict[str, Any] = Field(default_factory=dict)
    source_node_id: str | None = None