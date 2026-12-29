from typing import Literal

from pydantic import BaseModel


class Dependency(BaseModel):
    type: str
    name: str
    category: Literal["external", "platform"] = "external"
    provider: str | None = None
    reference: str | None = None