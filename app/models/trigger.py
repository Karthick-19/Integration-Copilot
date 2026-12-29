from pydantic import BaseModel, Field


class TriggerInput(BaseModel):
    name: str
    label: str | None = None
    data_type: str | None = None
    required: bool = False


class TriggerOutput(BaseModel):
    name: str
    label: str | None = None
    data_type: str | None = None
    required: bool = False


class Trigger(BaseModel):
    id: str
    type: str
    provider: str
    operation: str

    inputs: list[TriggerInput] = Field(default_factory=list)
    outputs: list[TriggerOutput] = Field(default_factory=list)