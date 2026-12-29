from pydantic import BaseModel, Field


class ConditionRule(BaseModel):
    left: str
    operator: str
    right: str | None = None


class Condition(BaseModel):
    operator: str
    rules: list[ConditionRule] = Field(default_factory=list)

    def to_expression(self) -> str:
        operator_labels = {
            "equals": "=",
            "not_equals": "!=",
            "greater_than": ">",
            "less_than": "<",
            "greater_than_or_equal": ">=",
            "less_than_or_equal": "<=",
            "blank": "is blank",
            "not_blank": "is not blank",
        }
        parts = []
        for rule in self.rules:
            condition_operator = operator_labels.get(
                rule.operator,
                rule.operator.replace("_", " "),
            )
            parts.append(
                " ".join(
                    part
                    for part in (rule.left, condition_operator, rule.right)
                    if part
                )
            )
        return f" {self.operator.upper()} ".join(parts)