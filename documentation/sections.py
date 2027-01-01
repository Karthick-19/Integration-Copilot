from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.business_rule import BusinessRule
from app.models.data_flow import DataFlow
from app.models.dependency import Dependency
from app.models.error_handling import ErrorHandling
from app.models.response import Response
from app.models.trigger import TriggerInput


Provenance = Literal["declared", "observed", "inferred", "not_available"]
MappingClassification = Literal[
    "Direct",
    "Formula",
    "Conditional",
    "Default",
    "Derived",
    "Collection",
    "Filtered",
    "Unsupported",
]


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


class ArchitectureSummary(BaseModel):
    description: str
    systems: list[str] = Field(default_factory=list)
    pattern: str | None = None
    source_node_ids: list[str] = Field(default_factory=list)
    provenance: Provenance = "inferred"


class Scenario(BaseModel):
    name: str
    condition: str
    source_node_ids: list[str] = Field(default_factory=list)
    processing_path: list[str] = Field(default_factory=list)
    uses_common_pipeline: bool = False
    occurrences: int = 1
    provenance: Provenance = "declared"


class RuleSummary(BaseModel):
    id: str
    name: str
    condition: str
    actions: list[str] = Field(default_factory=list)
    category: str
    applies_to: list[str] = Field(default_factory=list)
    occurrences: int = 1
    source_node_ids: list[str] = Field(default_factory=list)
    provenance: Provenance = "declared"


class ObservedInputField(BaseModel):
    path: str
    source_node_ids: list[str] = Field(default_factory=list)
    used_by: list[str] = Field(default_factory=list)
    provenance: Provenance = "observed"


class InputContractSummary(BaseModel):
    declared_fields: list[TriggerInput] = Field(default_factory=list)
    observed_fields: list[ObservedInputField] = Field(default_factory=list)
    authoritative_schema_available: bool = False


class TransformationItem(BaseModel):
    source_path: str
    target_path: str
    classification: MappingClassification
    expression: str | None = None
    repeats_over: str | None = None
    branch_ids: list[str] = Field(default_factory=list)
    source_node_ids: list[str] = Field(default_factory=list)
    occurrences: int = 1
    provenance: Provenance = "declared"
    classification_provenance: Provenance = "inferred"


class TransformationGroup(BaseModel):
    name: str
    items: list[TransformationItem] = Field(default_factory=list)


class TransformationMetrics(BaseModel):
    total: int = 0
    unique: int = 0
    direct: int = 0
    formula: int = 0
    conditional: int = 0
    derived: int = 0
    collection: int = 0
    filtered: int = 0
    unsupported: int = 0
    hotspots: list[str] = Field(default_factory=list)


class VariableConstant(BaseModel):
    name: str
    value: str | None = None
    value_type: str | None = None
    purpose: str = "Not available from source"
    set_from: str = "Not available from source"
    used_by: list[str] = Field(default_factory=list)
    source_node_ids: list[str] = Field(default_factory=list)
    provenance: Provenance = "declared"


class ErrorDecision(BaseModel):
    situation: str
    detection: str
    behavior: str
    retry: str
    final_response: str
    source_node_ids: list[str] = Field(default_factory=list)
    provenance: Provenance = "declared"


class DocumentationGap(BaseModel):
    gap: str
    impact: str
    affected_area: str
    recommended_follow_up: str
    source_node_ids: list[str] = Field(default_factory=list)
    provenance: Provenance = "not_available"


class QualityArea(BaseModel):
    area: str
    status: Literal["Complete", "Partial", "Not Available", "Unsupported"]
    confidence: Literal["High", "Medium", "Low"]


class DocumentationMetrics(BaseModel):
    total_steps: int = 0
    conditions: int = 0
    branches: int = 0
    scenarios: int = 0
    business_rules: int = 0
    unique_business_rules: int = 0
    total_mappings: int = 0
    unique_mappings: int = 0
    external_dependencies: int = 0
    unsupported_steps: int = 0
    try_catch_blocks: int = 0
    retry_configurations: int = 0
    formula_transformations: int = 0
    conditional_transformations: int = 0


class ChangeImpact(BaseModel):
    item: str
    used_by_scenarios: int = 0
    used_by_mappings: int = 0
    used_by_response_fields: int = 0
    used_by_rules: int = 0
    impact: Literal["High", "Medium", "Low"]
    source_node_ids: list[str] = Field(default_factory=list)
    provenance: Provenance = "inferred"


class DeveloperInsight(BaseModel):
    category: str
    severity: Literal["INFO", "LOW", "MEDIUM", "HIGH"]
    summary: str
    source_node_ids: list[str] = Field(default_factory=list)
    provenance: Provenance = "inferred"


class StaticFinding(BaseModel):
    category: str
    severity: Literal["LOW", "MEDIUM", "HIGH"]
    finding: str
    evidence: str
    source_node_ids: list[str] = Field(default_factory=list)


class ProcessingStep(BaseModel):
    node_id: str
    type: str
    name: str
    sequence: int = 0
    provider: str | None = None
    operation: str | None = None
    uuid: str | None = None
    coverage_reason: str | None = None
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
    at_a_glance: dict[str, str] = Field(default_factory=dict)
    architecture: ArchitectureSummary | None = None
    architecture_diagram: str = ""
    scenarios: list[Scenario] = Field(default_factory=list)
    scenario_diagram: str = ""
    input_contract: InputContractSummary = Field(
        default_factory=InputContractSummary
    )
    rule_summaries: list[RuleSummary] = Field(default_factory=list)
    transformation_groups: list[TransformationGroup] = Field(
        default_factory=list
    )
    transformation_metrics: TransformationMetrics = Field(
        default_factory=TransformationMetrics
    )
    variables_constants: list[VariableConstant] = Field(default_factory=list)
    error_decisions: list[ErrorDecision] = Field(default_factory=list)
    documentation_gaps: list[DocumentationGap] = Field(default_factory=list)
    quality: list[QualityArea] = Field(default_factory=list)
    static_findings: list[StaticFinding] = Field(default_factory=list)
    metrics: DocumentationMetrics = Field(default_factory=DocumentationMetrics)
    change_impact: list[ChangeImpact] = Field(default_factory=list)
    developer_insights: list[DeveloperInsight] = Field(default_factory=list)

    def to_json_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")
