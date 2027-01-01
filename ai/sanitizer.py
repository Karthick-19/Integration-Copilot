import re

from app.models.condition import Condition
from app.models.contract import SourceContract
from app.models.node import Node

from .models import (
    AISafeContract,
    SafeBusinessRule,
    SafeDataFlow,
    SafeErrorHandling,
    SafeInput,
    SafeProcessingStep,
    SafeResponse,
)


_SENSITIVE_KEY_RE = re.compile(
    r"(?:api[_-]?key|access[_-]?key|token|secret|password|passwd|"
    r"credential|authorization|connection|private[_-]?key|auth)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"\b(?:https?://|ftp://|www\.)[^\s<>\"']+", re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"\b(?:[A-Z0-9-]+\.)+"
    r"(?:com|org|net|edu|gov|mil|int|io|co|ai|app|dev|info|biz|me|"
    r"us|uk|ca|au|de|fr|jp|in|nz|ch|nl|se|no|es|it|ru|cn|br|mx|"
    r"example|test|invalid|local)"
    r"(?![A-Z0-9_-])(?::\d+)?(?:/[^\s<>\"']*)?",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(
    r"\bBearer\s+[A-Z0-9._~+/-]+=*",
    re.IGNORECASE,
)
_CREDENTIAL_ASSIGNMENT_RE = re.compile(
    r"\b(client[_-]?secret|access[_-]?token|api[_-]?key|access[_-]?key|"
    r"token|secret|password|passwd|credential|authorization|"
    r"connection[_-]?string|private[_-]?key)"
    r"\b\s*[:=]\s*(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)",
    re.IGNORECASE,
)
_SENSITIVE_COMPARISON_RE = re.compile(
    r"\b([A-Z0-9_.-]*(?:client[_-]?secret|access[_-]?token|api[_-]?key|"
    r"access[_-]?key|token|secret|password|passwd|credential|"
    r"authorization|private[_-]?key))\b\s+"
    r"(not\s+blank|equals?(?:_to)?|not_equals?|is|contains|blank|==|!=|=)"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|[^\s,;]+))?",
    re.IGNORECASE,
)
_JWT_RE = re.compile(
    r"\beyJ[A-Z0-9_-]{10,}\.[A-Z0-9_-]{10,}\.[A-Z0-9_-]{10,}\b",
    re.IGNORECASE,
)
_AWS_ACCESS_KEY_RE = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)


class AISanitizer:
    """Create a minimized, redacted representation for an AI client."""

    def sanitize(self, contract: SourceContract) -> AISafeContract:
        integration = contract.integration
        trigger = contract.trigger
        return AISafeContract(
            integration_name=self._clean(integration.name),
            integration_description=(
                self._clean(integration.description)
                if integration.description is not None
                else None
            ),
            status=self._clean(integration.status),
            version=integration.version,
            trigger_type=self._clean(trigger.type),
            trigger_provider=self._clean(trigger.provider),
            trigger_operation=self._clean(trigger.operation),
            inputs=[
                SafeInput(
                    name=self._clean(field.name, field_name=field.name),
                    data_type=(
                        self._clean(field.data_type)
                        if field.data_type is not None
                        else None
                    ),
                    required=field.required,
                    allowed_values=[
                        self._clean(value)
                        for value in field.allowed_values
                    ],
                )
                for field in trigger.inputs
            ],
            processing_steps=[
                self._sanitize_node(node)
                for node in sorted(
                    contract.nodes,
                    key=lambda item: item.sequence,
                )
            ],
            business_rules=[
                SafeBusinessRule(
                    source_node_id=rule.source_node_id,
                    condition=self._clean(rule.condition),
                    actions=[
                        self._clean(action)
                        for action in rule.actions
                    ],
                )
                for rule in contract.business_rules
            ],
            data_flows=[
                SafeDataFlow(
                    source_node_ids=sorted(
                        {
                            flow.source.node_id,
                            flow.target.node_id,
                        }
                    ),
                    source_path=self._sanitize_path(flow.source.path),
                    target_path=self._sanitize_path(flow.target.path),
                    transformation_type=self._clean(
                        flow.transformation.type
                    ),
                )
                for flow in contract.data_flows
            ],
            dependencies=[
                self._clean(dependency.name)
                for dependency in contract.dependencies
            ],
            error_handling=[
                SafeErrorHandling(
                    source_node_ids=error.source_node_ids
                    or [error.scope_node_id],
                    strategy=self._clean(error.strategy),
                    retry_enabled=error.retry.enabled,
                    max_attempts=error.retry.max_attempts,
                    retry_interval=error.retry.interval,
                    actions=[
                        self._clean(action)
                        for action in error.actions
                    ],
                )
                for error in contract.error_handling
            ],
            responses=[
                SafeResponse(
                    source_node_id=response.source_node_id,
                    status_code=response.status_code,
                    type=self._clean(response.type),
                    fields=[
                        self._clean(name, field_name=name)
                        for name in response.body
                    ],
                )
                for response in contract.responses
            ],
        )

    def _sanitize_node(self, node: Node) -> SafeProcessingStep:
        return SafeProcessingStep(
            source_node_id=node.id,
            type=self._clean(node.type),
            label=self._clean(node.label) if node.label is not None else None,
            provider=(
                self._clean(node.provider)
                if node.provider is not None
                else None
            ),
            operation=(
                self._clean(node.operation)
                if node.operation is not None
                else None
            ),
            condition=self._sanitize_condition(node.condition),
            children=[
                self._sanitize_node(child)
                for child in sorted(
                    node.children,
                    key=lambda item: item.sequence,
                )
            ],
        )

    def _sanitize_condition(self, condition: Condition | None) -> str | None:
        if condition is None or not condition.rules:
            return None

        expressions = []
        for rule in condition.rules:
            if self._is_sensitive_key(rule.left):
                left = "[REDACTED]"
                right = "[REDACTED]" if rule.right is not None else None
            else:
                left = self._clean(rule.left)
                right = (
                    self._clean(rule.right)
                    if rule.right is not None
                    else None
                )
            expression = f"{left} {self._clean(rule.operator)}"
            if right is not None:
                expression = f"{expression} {right}"
            expressions.append(expression)

        return f" {condition.operator.upper()} ".join(expressions)

    def _sanitize_path(self, path: str) -> str:
        if any(self._is_sensitive_key(part) for part in path.split(".")):
            return "[REDACTED]"
        return self._clean(path)

    @staticmethod
    def _is_sensitive_key(field_name: str | None) -> bool:
        return bool(field_name and _SENSITIVE_KEY_RE.search(field_name))

    def _clean(
        self,
        value: str | None,
        field_name: str | None = None,
    ) -> str:
        if value is None:
            return ""
        if self._is_sensitive_key(field_name):
            return "[REDACTED]"

        sanitized = _PRIVATE_KEY_RE.sub("[REDACTED_PRIVATE_KEY]", value)
        sanitized = _BEARER_RE.sub("Bearer [REDACTED]", sanitized)
        sanitized = _SENSITIVE_COMPARISON_RE.sub(
            self._redact_comparison,
            sanitized,
        )
        sanitized = _CREDENTIAL_ASSIGNMENT_RE.sub(
            r"\1=[REDACTED]",
            sanitized,
        )
        sanitized = _JWT_RE.sub("[REDACTED_TOKEN]", sanitized)
        sanitized = _AWS_ACCESS_KEY_RE.sub("[REDACTED_KEY]", sanitized)
        sanitized = _EMAIL_RE.sub("[REDACTED_EMAIL]", sanitized)
        sanitized = _URL_RE.sub("[REDACTED_URL]", sanitized)
        return _DOMAIN_RE.sub("[REDACTED_URL]", sanitized)

    @staticmethod
    def _redact_comparison(match: re.Match[str]) -> str:
        redacted = f"[REDACTED] {match.group(2)}"
        if match.group(0).strip() != f"{match.group(1)} {match.group(2)}":
            redacted += " [REDACTED]"
        return redacted
