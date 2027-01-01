from pydantic import BaseModel


class DataFlowEndpoint(BaseModel):
    node_id: str
    path: str


class Transformation(BaseModel):
    type: str
    expression: str | None = None


class DataFlow(BaseModel):
    source: DataFlowEndpoint
    target: DataFlowEndpoint
    transformation: Transformation
    occurrences: int = 1
    branch_id: str = "common"