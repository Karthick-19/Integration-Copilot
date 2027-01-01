from pydantic import BaseModel, Field


class RetryConfig(BaseModel):
    configured: bool = False
    enabled: bool = False
    max_attempts: int = 0
    interval: int = 0
    interval_unit: str | None = None


class ErrorHandling(BaseModel):
    scope_node_id: str
    strategy: str
    retry: RetryConfig = Field(default_factory=RetryConfig)
    actions: list[str] = Field(default_factory=list)
    source_node_ids: list[str] = Field(default_factory=list)