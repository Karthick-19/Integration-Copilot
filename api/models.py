from typing import Any

from pydantic import BaseModel, ConfigDict, StrictBool

from application.pipeline import PipelineResult


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipe: dict[str, Any]
    include_ai: StrictBool = False


class AnalyzeResponse(PipelineResult):
    pass


class HealthResponse(BaseModel):
    status: str = "ok"
