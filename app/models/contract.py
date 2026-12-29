from pydantic import BaseModel, Field

from .source import Source
from .integration import Integration
from .trigger import Trigger
from .node import Node
from .data_flow import DataFlow
from .dependency import Dependency
from .business_rule import BusinessRule
from .error_handling import ErrorHandling
from .response import Response


class SourceContract(BaseModel):
    contract_version: str

    source: Source
    integration: Integration
    trigger: Trigger

    nodes: list[Node] = Field(default_factory=list)
    data_flows: list[DataFlow] = Field(default_factory=list)
    dependencies: list[Dependency] = Field(default_factory=list)
    business_rules: list[BusinessRule] = Field(default_factory=list)
    error_handling: list[ErrorHandling] = Field(default_factory=list)
    responses: list[Response] = Field(default_factory=list)