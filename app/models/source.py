from pydantic import BaseModel


class Source(BaseModel):
    platform: str
    source_type: str
    source_id: str
    source_version: int