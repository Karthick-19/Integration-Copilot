from __future__ import annotations

from typing import TYPE_CHECKING

from app.models.data_flow import DataFlow
from app.models.error_handling import ErrorHandling
from app.models.response import Response
from app.models.trigger import TriggerInput

from .sections import Documentation, ProcessingStep

if TYPE_CHECKING:
    from ai.models import AIAnalysis


class MarkdownRenderer:
    """Render structured integration documentation as Markdown."""

    def render(
        self,
        documentation: Documentation,
        analysis: AIAnalysis | None = None,
    ) -> str:
        provider_names = {
            dependency.provider: dependency.name
            for dependency in documentation.dependencies
            if dependency.provider
        }
        node_labels = self._build_node_labels(
            documentation,
            provider_names,
        )
        lines = [
            f"# {self._escape(documentation.title)}",
            "",
            "## Overview",
            "",
            self._escape(documentation.overview),
            "",
            "## Integration",
            "",
            f"- **Status:** {self._escape(documentation.integration.status)}",
            f"- **Version:** {documentation.integration.version}",
        ]
        if documentation.integration.concurrency is not None:
            lines.append(
                f"- **Concurrency:** {documentation.integration.concurrency}"
            )

        lines.extend(
            [
                "",
                "## Trigger",
                "",
                f"- **Type:** {self._escape(self._format_trigger_type(documentation.trigger.type))}",
                "- **Provider:** "
                + self._escape(
                    provider_names.get(
                        documentation.trigger.provider,
                        documentation.trigger.provider,
                    )
                ),
                "- **Operation:** "
                + self._escape(
                    self._format_operation(documentation.trigger.operation)
                ),
                "",
                "### Inputs",
                "",
            ]
        )
        lines.extend(
            self._render_fields(documentation.trigger.inputs)
        )

        lines.extend(["", "## Processing Flow", ""])
        if documentation.processing_flow:
            for step in documentation.processing_flow:
                self._render_step(
                    step,
                    lines,
                    depth=0,
                    provider_names=provider_names,
                )
        else:
            lines.append("- Not specified in source contract.")

        lines.extend(["", "## Flow Diagram", ""])
        if documentation.flow_diagram:
            lines.extend(
                [
                    "```mermaid",
                    documentation.flow_diagram,
                    "```",
                    "",
                ]
            )
        else:
            lines.append("Not specified in source contract.")

        lines.extend(["", "## Business Rules", ""])
        if documentation.business_rules:
            for index, rule in enumerate(documentation.business_rules, start=1):
                lines.extend(
                    [
                        f"### Rule {index}",
                        "",
                        f"- **Condition:** {self._escape(rule.condition)}",
                        "- **Actions:**",
                    ]
                )
                lines.extend(
                    f"  - {self._escape(action.replace('_', ' ').capitalize())}"
                    for action in rule.actions
                )
                if rule.source_node_id:
                    lines.append(
                        "- **Source step:** "
                        + self._escape(
                            node_labels.get(
                                rule.source_node_id,
                                "Condition block",
                            )
                        )
                    )
                lines.append("")
        else:
            lines.append("Not specified in source contract.")

        lines.extend(["## Data Flows", ""])
        if documentation.data_flows:
            lines.extend(
                self._render_data_flows(
                    documentation.data_flows,
                    node_labels,
                )
            )
        else:
            lines.append("Not specified in source contract.")

        lines.extend(["", "## Dependencies", ""])
        if documentation.dependencies:
            for category, heading in (
                ("external", "External services"),
                ("platform", "Platform components"),
            ):
                dependencies = [
                    dependency
                    for dependency in documentation.dependencies
                    if dependency.category == category
                ]
                if dependencies:
                    lines.extend(["", f"### {heading}", ""])
                    lines.extend(
                        f"- {self._escape(dependency.name)}"
                        for dependency in dependencies
                    )
        else:
            lines.append("Not specified in source contract.")

        lines.extend(["", "## Error Handling", ""])
        if documentation.error_handling:
            for error_handling in documentation.error_handling:
                lines.extend(
                    self._render_error_handling(
                        error_handling,
                        node_labels,
                    )
                )
        else:
            lines.append("Not specified in source contract.")

        lines.extend(["", "## Responses", ""])
        if documentation.responses:
            for response in documentation.responses:
                lines.extend(self._render_response(response))
        else:
            lines.append("Not specified in source contract.")

        if analysis is not None:
            lines.extend(self._render_analysis(analysis))

        return "\n".join(lines).rstrip() + "\n"

    @staticmethod
    def _build_node_labels(
        documentation: Documentation,
        provider_names: dict[str, str],
    ) -> dict[str, str]:
        labels = {documentation.trigger.id: "API request"}

        def visit(step: ProcessingStep) -> None:
            if step.type in {"try", "catch"}:
                label = "TRY / CATCH block"
            else:
                label = step.name
                if step.provider:
                    provider = provider_names.get(step.provider, step.provider)
                    label = f"{provider} — {label}"
            labels[step.node_id] = label
            for child in step.children:
                visit(child)

        for step in documentation.processing_flow:
            visit(step)
        return labels

    def _render_analysis(self, analysis: AIAnalysis) -> list[str]:
        sections = [
            ("Summary", analysis.summary),
            ("Business Purpose", analysis.business_purpose),
            ("Processing Explanation", analysis.processing_explanation),
            ("Complex Logic Explanation", analysis.complex_logic_explanation),
        ]
        lists = [
            ("Business Rule Explanations", analysis.business_rule_explanations),
            ("Potential Risks", analysis.risks),
            (
                "Operational Considerations",
                analysis.operational_considerations,
            ),
            ("Recommendations", analysis.recommendations),
        ]
        if not any(value.strip() for _, value in sections) and not any(
            values for _, values in lists
        ):
            return []

        lines = ["", "## AI Analysis", ""]
        for heading, value in sections:
            if value.strip():
                lines.extend(
                    [
                        f"### {heading}",
                        "",
                        self._escape(value),
                        "",
                    ]
                )
        for heading, values in lists:
            if values:
                lines.extend([f"### {heading}", ""])
                lines.extend(
                    f"- {self._escape(value)}"
                    for value in values
                )
                lines.append("")
        return lines

    def _render_step(
        self,
        step: ProcessingStep,
        lines: list[str],
        depth: int,
        provider_names: dict[str, str],
    ) -> None:
        indent = "  " * depth
        description = self._escape(step.name)
        if step.provider:
            description = (
                f"{self._escape(provider_names.get(step.provider, step.provider))}"
                f" — {description}"
            )
        type_label = {
            "unsupported": "Step",
            "condition": "Condition",
        }.get(step.type, step.type.replace("_", " ").title())
        lines.append(f"{indent}- **{self._escape(type_label)}:** {description}")
        if step.condition:
            lines.append(
                f"{indent}  - **Condition:** {self._escape(step.condition)}"
            )
        for child in step.children:
            self._render_step(
                child,
                lines,
                depth + 1,
                provider_names,
            )

    def _render_fields(self, fields: list[TriggerInput]) -> list[str]:
        if not fields:
            return ["- Not specified in source contract."]

        lines = []
        for field in fields:
            details = [f"`{self._escape(field.name)}`"]
            if field.data_type:
                details.append(self._escape(field.data_type))
            details.append("required" if field.required else "optional")
            lines.append(f"- {' — '.join(details)}")
        return lines

    def _render_data_flows(
        self,
        flows: list[DataFlow],
        node_labels: dict[str, str],
    ) -> list[str]:
        groups: dict[str, list[DataFlow]] = {}
        for flow in flows:
            groups.setdefault(flow.target.node_id, []).append(flow)

        lines: list[str] = []
        for target_node_id, group_flows in groups.items():
            target_label = node_labels.get(
                target_node_id,
                "Integration step",
            )
            source_labels: list[str] = []
            for flow in group_flows:
                source_label = node_labels.get(
                    flow.source.node_id,
                    "Integration step",
                )
                if (
                    source_label != target_label
                    and source_label not in source_labels
                ):
                    source_labels.append(source_label)
            title = (
                f"{' + '.join(source_labels)} → {target_label}"
                if source_labels
                else target_label
            )
            lines.extend(
                [
                    f"### {self._escape(title)}",
                    "",
                    "| Source field | Target field | Transformation |",
                    "| --- | --- | --- |",
                ]
            )
            for flow in group_flows:
                source_label = node_labels.get(
                    flow.source.node_id,
                    "Integration step",
                )
                source_field = (
                    f"`{self._escape_table_cell(source_label)}` · "
                    f"`{self._escape_table_cell(flow.source.path)}`"
                )
                target_field = (
                    f"`{self._escape_table_cell(flow.target.path)}`"
                )
                transformation = flow.transformation.type.replace(
                    "_",
                    " ",
                ).title()
                if flow.transformation.expression and (
                    flow.transformation.type != "direct"
                    or flow.transformation.expression != flow.source.path
                ):
                    transformation += f": {flow.transformation.expression}"
                lines.append(
                    "| "
                    f"{source_field} | {target_field} | "
                    f"{self._escape_table_cell(transformation)} |"
                )
            lines.append("")
        return lines

    def _render_error_handling(
        self,
        error_handling: ErrorHandling,
        node_labels: dict[str, str],
    ) -> list[str]:
        scope = node_labels.get(
            error_handling.scope_node_id,
            "TRY / CATCH block",
        )
        lines = [
            f"- **Scope:** {self._escape(scope)}",
            f"- **Strategy:** {self._escape(error_handling.strategy.title())}",
        ]
        retry = error_handling.retry
        lines.append(
            "- **Retry:** "
            + (
                f"enabled, up to {retry.max_attempts} attempts "
                f"(interval {retry.interval})"
                if retry.enabled
                else "disabled"
            )
        )
        lines.append("- **Actions:**")
        lines.extend(
            f"  - {self._escape(action.replace('_', ' ').title())}"
            for action in error_handling.actions
        )
        if not error_handling.actions:
            lines.append("  - None specified")
        return lines + [""]

    def _render_response(self, response: Response) -> list[str]:
        lines = [
            f"### {response.status_code} — {self._escape(response.type.title())}",
            "",
            "Returns:",
            "",
        ]
        if response.body:
            for name, details in response.body.items():
                lines.append(f"- `{self._escape(name)}`")
                if isinstance(details, dict):
                    data_type = details.get("data_type")
                    if data_type:
                        lines[-1] += f" ({self._escape(str(data_type))})"
        else:
            lines.append("- No response fields specified.")
        lines.append("")
        return lines

    @staticmethod
    def _format_operation(operation: str) -> str:
        return operation.replace("_", " ").title()

    @staticmethod
    def _format_trigger_type(trigger_type: str) -> str:
        return "API" if trigger_type.lower() == "api" else trigger_type.title()

    @staticmethod
    def _escape(value: str) -> str:
        return (
            value.replace("\\", "\\\\")
            .replace("`", "\\`")
            .replace("\n", " ")
            .replace("\r", " ")
        )

    @classmethod
    def _escape_table_cell(cls, value: str) -> str:
        return cls._escape(value).replace("|", "\\|")
