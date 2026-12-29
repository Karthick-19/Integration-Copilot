from typing import Any

from pydantic import BaseModel, Field

from app.models.business_rule import BusinessRule
from app.models.data_flow import DataFlow
from app.models.dependency import Dependency
from app.models.error_handling import ErrorHandling
from app.models.response import Response
from app.models.trigger import TriggerInput


class IntegrationSummary(BaseModel):
    name: str
    description: str | None = None
    version: int
    status: str
    concurrency: int | None = None


class TriggerSummary(BaseModel):
    id: str
    type: str
    provider: str
    operation: str
    inputs: list[TriggerInput] = Field(default_factory=list)


class ProcessingStep(BaseModel):
    node_id: str
    type: str
    name: str
    provider: str | None = None
    operation: str | None = None
    condition: str | None = None
    children: list["ProcessingStep"] = Field(default_factory=list)


ProcessingStep.model_rebuild()


class Documentation(BaseModel):
    title: str
    overview: str
    integration: IntegrationSummary
    trigger: TriggerSummary
    processing_flow: list[ProcessingStep] = Field(default_factory=list)
    flow_diagram: str = ""
    business_rules: list[BusinessRule] = Field(default_factory=list)
    data_flows: list[DataFlow] = Field(default_factory=list)
    dependencies: list[Dependency] = Field(default_factory=list)
    error_handling: list[ErrorHandling] = Field(default_factory=list)
    responses: list[Response] = Field(default_factory=list)

    def to_json_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")
