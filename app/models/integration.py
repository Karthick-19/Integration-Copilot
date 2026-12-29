from pydantic import BaseModel


class Integration(BaseModel):
    name: str
    description: str | None = None
    version: int
    status: str
    concurrency: int | None = None