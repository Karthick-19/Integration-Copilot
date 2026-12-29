from pydantic import BaseModel, Field


class RetryConfig(BaseModel):
    enabled: bool = False
    max_attempts: int = 0
    interval: int = 0


class ErrorHandling(BaseModel):
    scope_node_id: str
    strategy: str
    retry: RetryConfig = Field(default_factory=RetryConfig)
    actions: list[str] = Field(default_factory=list)