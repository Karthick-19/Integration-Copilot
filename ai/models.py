from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SafeInput(_StrictModel):
    name: str
    data_type: str | None = None
    required: bool = False
    allowed_values: list[str] = Field(default_factory=list)


class SafeProcessingStep(_StrictModel):
    source_node_id: str
    type: str
    label: str | None = None
    provider: str | None = None
    operation: str | None = None
    condition: str | None = None
    children: list["SafeProcessingStep"] = Field(default_factory=list)


SafeProcessingStep.model_rebuild()


class SafeBusinessRule(_StrictModel):
    source_node_id: str | None = None
    condition: str
    actions: list[str] = Field(default_factory=list)


class SafeDataFlow(_StrictModel):
    source_node_ids: list[str] = Field(default_factory=list)
    source_path: str
    target_path: str
    transformation_type: str


class SafeErrorHandling(_StrictModel):
    source_node_ids: list[str] = Field(default_factory=list)
    strategy: str
    retry_enabled: bool
    max_attempts: int
    retry_interval: int
    actions: list[str] = Field(default_factory=list)


class SafeResponse(_StrictModel):
    source_node_id: str | None = None
    status_code: int
    type: str
    fields: list[str] = Field(default_factory=list)


class AISafeContract(_StrictModel):
    integration_name: str
    integration_description: str | None = None
    status: str
    version: int
    trigger_type: str
    trigger_provider: str
    trigger_operation: str
    inputs: list[SafeInput] = Field(default_factory=list)
    processing_steps: list[SafeProcessingStep] = Field(default_factory=list)
    business_rules: list[SafeBusinessRule] = Field(default_factory=list)
    data_flows: list[SafeDataFlow] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    error_handling: list[SafeErrorHandling] = Field(default_factory=list)
    responses: list[SafeResponse] = Field(default_factory=list)
    omitted_items: dict[str, int] = Field(default_factory=dict)


class AnalysisPrompt(_StrictModel):
    system: str
    user: str


class AIAnalysis(_StrictModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = ""
    business_purpose: str = ""
    processing_explanation: str = ""
    complex_logic_explanation: str = ""
    business_rule_explanations: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    operational_considerations: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    insights: list["AIInsight"] = Field(default_factory=list)

    def to_json_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class AIInsight(_StrictModel):
    category: str
    severity: Literal["INFO", "LOW", "MEDIUM", "HIGH"] = "INFO"
    summary: str
    source_node_ids: list[str] = Field(default_factory=list)


AIAnalysis.model_rebuild()
