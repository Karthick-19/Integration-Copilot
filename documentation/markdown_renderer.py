from __future__ import annotations

import html
import json
import re
from typing import TYPE_CHECKING

from app.models.data_flow import DataFlow
from app.models.error_handling import ErrorHandling
from app.models.response import Response
from app.models.trigger import TriggerInput

from .sections import Documentation, ProcessingStep, TransformationGroup
from .safety import normalize_workato_display_text, redact_source_text

if TYPE_CHECKING:
    from ai.models import AIAnalysis

_SENSITIVE_FIELD_NAME = re.compile(
    r"(?:api[_-]?key|access[_-]?key|token|secret|password|credential|"
    r"authorization|private[_-]?key)",
    re.IGNORECASE,
)


class MarkdownRenderer:
    """Render structured integration documentation as Markdown."""

    def render(
        self,
        documentation: Documentation,
        analysis: AIAnalysis | None = None,
        *,
        ai_error: str | None = None,
    ) -> str:
        lines = [
            f"# {self._escape(documentation.title)}",
            "",
            self._escape(documentation.overview),
            "",
            "## At a Glance",
            "",
            "| Property | Value |",
            "| --- | --- |",
        ]
        lines.extend(
            self._table_rows(
                [
                    (key, value)
                    for key, value in documentation.at_a_glance.items()
                ]
            )
        )
        lines.extend(
            [
                "",
                "## Developer Quick Start",
                "",
                "1. Review the Supported Scenarios and routing evidence.",
                "2. Follow the common processing path and architecture diagram.",
                "3. Check key transformations and the mapping appendix.",
                "4. Verify dependencies, response behavior, and retry policy.",
                "5. Review documentation gaps and unsupported steps.",
                "6. Use source node IDs in Detailed Recipe Flow to trace behavior.",
                "",
                "## Contents",
                "",
            ]
        )
        for heading, anchor in self._contents():
            lines.append(f"- [{heading}](#{anchor})")

        lines.extend(["", "## 1. Executive Summary", ""])
        lines.append(self._escape(documentation.overview))
        if documentation.architecture:
            lines.append(
                f"\n**Observed architecture:** "
                f"{self._escape(documentation.architecture.description)}."
            )
            lines.append(
                "\n**Provenance:** Inferred presentation of declared trigger, "
                "step, and dependency facts."
            )
        if documentation.scenarios:
            lines.append(
                f"\n**Routing:** {len(documentation.scenarios)} distinct "
                "multi-field scenario combinations were identified from "
                "manifest conditions."
            )

        lines.extend(["", "## 2. Architecture", ""])
        lines.extend(self._render_diagram(documentation.architecture_diagram))
        if documentation.architecture and documentation.architecture.systems:
            lines.extend(
                [
                    "",
                    "**Systems referenced:** "
                    + ", ".join(
                        f"`{self._escape(system)}`"
                        for system in documentation.architecture.systems
                    ),
                ]
            )
        else:
            lines.append("Systems not available from source.")

        lines.extend(["", "## 3. Integration Profile", ""])
        profile = [
            ("Status", documentation.integration.status),
            ("Version", str(documentation.integration.version)),
            ("Trigger", documentation.trigger.type),
            ("Trigger provider", documentation.trigger.provider),
            ("Trigger operation", documentation.trigger.operation),
        ]
        if documentation.integration.concurrency is not None:
            profile.append(
                ("Concurrency", str(documentation.integration.concurrency))
            )
        lines.extend(self._table_rows(profile))

        lines.extend(["", "## 4. Supported Scenarios", ""])
        lines.extend(self._render_scenarios(documentation))

        lines.extend(["", "## 5. Trigger & Input Contract", ""])
        lines.extend(self._render_input_contract(documentation))

        lines.extend(["", "## 6. End-to-End Processing", ""])
        lines.extend(self._render_end_to_end(documentation))

        lines.extend(["", "## 7. Business Rules", ""])
        lines.extend(self._render_rule_summaries(documentation))

        lines.extend(["", "## 8. Data Transformation", ""])
        lines.extend(self._render_transformation_summary(documentation))

        lines.extend(["", "## 9. Dependencies", ""])
        lines.extend(self._render_dependencies(documentation))

        lines.extend(["", "## 10. Error Handling", ""])
        lines.extend(self._render_error_decisions(documentation))
        lines.extend(self._render_retry_policy(documentation))

        lines.extend(["", "## 11. Response Contract", ""])
        lines.extend(self._render_response_contract(documentation))

        lines.extend(["", "## 12. Important Variables & Constants", ""])
        lines.extend(self._render_variables(documentation))

        lines.extend(["", "## 13. Documentation Gaps", ""])
        lines.extend(self._render_gaps(documentation))

        lines.extend(
            [
                "",
                "## 14. Recipe Audit / Potential Bugs (Static Analysis)",
                "",
            ]
        )
        lines.extend(self._render_static_findings(documentation))

        lines.extend(["", "## 15. Developer Insights", ""])
        lines.extend(
            self._render_developer_insights(
                documentation,
                analysis,
                ai_error,
            )
        )

        lines.extend(["", "## Documentation Quality", ""])
        lines.extend(self._render_quality(documentation))

        lines.extend(["", "## Complexity Metrics", ""])
        lines.extend(self._render_metrics(documentation))

        lines.extend(["", "## Change Impact", ""])
        lines.extend(self._render_change_impact(documentation))

        lines.extend(["", "## 16. Detailed Recipe Flow", ""])
        lines.extend(self._render_detailed_flow(documentation))

        lines.extend(["", "## 17. Complete Field Mapping", ""])
        lines.extend(self._render_complete_mappings(documentation))

        return "\n".join(lines).rstrip() + "\n"

    @staticmethod
    def _contents() -> list[tuple[str, str]]:
        return [
            ("Executive Summary", "1-executive-summary"),
            ("Architecture", "2-architecture"),
            ("Integration Profile", "3-integration-profile"),
            ("Supported Scenarios", "4-supported-scenarios"),
            ("Trigger & Input Contract", "5-trigger-input-contract"),
            ("End-to-End Processing", "6-end-to-end-processing"),
            ("Business Rules", "7-business-rules"),
            ("Data Transformation", "8-data-transformation"),
            ("Dependencies", "9-dependencies"),
            ("Error Handling", "10-error-handling"),
            ("Response Contract", "11-response-contract"),
            ("Important Variables & Constants", "12-important-variables-constants"),
            ("Documentation Gaps", "13-documentation-gaps"),
            (
                "Recipe Audit / Potential Bugs (Static Analysis)",
                "14-recipe-audit-potential-bugs-static-analysis",
            ),
            ("Developer Insights", "15-developer-insights"),
            ("Documentation Quality", "documentation-quality"),
            ("Complexity Metrics", "complexity-metrics"),
            ("Change Impact", "change-impact"),
            ("Detailed Recipe Flow", "16-detailed-recipe-flow"),
            ("Complete Field Mapping", "17-complete-field-mapping"),
        ]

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

    @classmethod
    def _table_rows(cls, rows: list[tuple[str, str]]) -> list[str]:
        if not rows:
            return ["Not available from source.", ""]
        return [
            f"| {cls._table_cell(label)} | {cls._table_cell(value)} |"
            for label, value in rows
        ] + [""]

    @classmethod
    def _markdown_table(
        cls,
        headers: list[str],
        rows: list[list[str]],
    ) -> list[str]:
        output = [
            "| " + " | ".join(cls._table_cell(header) for header in headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
        ]
        if not rows:
            output.append(
                "| " + " | ".join("Not available from source" for _ in headers) + " |"
            )
        else:
            output.extend(
                "| " + " | ".join(cls._table_cell(cell) for cell in row) + " |"
                for row in rows
            )
        output.append("")
        return output

    @classmethod
    def _table_cell(cls, value: str) -> str:
        return cls._escape(str(value)).replace("|", "\\|")

    @staticmethod
    def _render_diagram(diagram: str) -> list[str]:
        if not diagram:
            return ["Architecture diagram not available from source.", ""]
        return ["```mermaid", diagram, "```", ""]

    def _render_scenarios(self, documentation: Documentation) -> list[str]:
        lines: list[str] = []
        if documentation.scenarios:
            rows = [
                [
                    scenario.name,
                    scenario.condition,
                    " → ".join(scenario.processing_path)
                    or "Path not parsed",
                    "Yes" if scenario.uses_common_pipeline else "Not established",
                    ", ".join(scenario.source_node_ids),
                    scenario.provenance.title(),
                ]
                for scenario in documentation.scenarios
            ]
            lines.extend(
                self._markdown_table(
                    [
                        "Scenario",
                        "Condition",
                        "Processing path",
                        "Common pipeline",
                        "Source nodes",
                        "Provenance",
                    ],
                    rows,
                )
            )
            if all(
                scenario.uses_common_pipeline
                for scenario in documentation.scenarios
            ):
                lines.append(
                    f"All {len(documentation.scenarios)} detected scenarios "
                    "share the same parsed processing path after selection."
                )
        else:
            lines.extend(
                [
                    "No multi-dimensional scenario matrix was derived. "
                    "The parsed condition rules remain available below; "
                    "no scenario combinations are inferred without repeated "
                    "multi-field equality conditions.",
                    "",
                ]
            )
        lines.extend(
            self._render_diagram(documentation.scenario_diagram)
        )
        return lines

    def _render_input_contract(
        self,
        documentation: Documentation,
    ) -> list[str]:
        contract = documentation.input_contract
        lines: list[str] = ["### Declared Inputs", ""]
        if not contract.authoritative_schema_available:
            lines.extend(
                [
                    "No authoritative input schema was declared in the source contract.",
                    "",
                ]
            )
        if contract.declared_fields:
            for required, heading in (
                (True, "Required Inputs"),
                (False, "Optional Inputs"),
            ):
                fields = [
                    field
                    for field in contract.declared_fields
                    if field.required is required
                ]
                lines.extend([f"#### {heading}", ""])
                if not fields:
                    lines.extend(["None declared in source schema.", ""])
                    continue
                lines.extend(
                    self._markdown_table(
                        ["Field", "Type", "Routing values", "Provenance"],
                        [
                            [
                                field.name,
                                field.data_type or "Not specified",
                                ", ".join(field.allowed_values)
                                or "Not present in schema",
                                "Declared",
                            ]
                            for field in fields
                        ],
                    )
                )
        lines.extend(["### Observed Input Fields", ""])
        if contract.observed_fields:
            lines.extend(
                self._markdown_table(
                    ["Observed path", "Used by", "Source nodes", "Provenance"],
                    [
                        [
                            field.path,
                            "; ".join(field.used_by),
                            ", ".join(field.source_node_ids),
                            "Observed",
                        ]
                        for field in contract.observed_fields
                    ],
                )
            )
        else:
            lines.extend(
                ["No additional input fields were observed in parsed conditions or mappings.", ""]
            )
        return lines

    def _render_end_to_end(
        self,
        documentation: Documentation,
    ) -> list[str]:
        lines: list[str] = []
        paths = [
            scenario.processing_path
            for scenario in documentation.scenarios
            if scenario.processing_path
        ]
        common_path = (
            paths[0]
            if paths and all(path == paths[0] for path in paths)
            else []
        )
        if common_path:
            lines.append("### Common Processing Pattern")
            lines.append("")
            lines.append(" → ".join(self._escape(step) for step in common_path))
            lines.append("")
        elif documentation.processing_flow:
            lines.extend(
                [
                    "A single common branch sequence could not be established "
                    "from the parsed tree. The following is the top-level "
                    "manifest order, not a claim that conditional branches all run:",
                    "",
                ]
            )
            for step in documentation.processing_flow:
                lines.append(
                    f"- {self._escape(step.name)} "
                    f"[Node: `{self._escape(step.node_id)}`]"
                )
            lines.append("")
        else:
            lines.extend(
                [
                    "Processing steps are not available from source. "
                    "Not specified in source contract.",
                    "",
                ]
            )
        return lines

    def _render_rule_summaries(
        self,
        documentation: Documentation,
    ) -> list[str]:
        if not documentation.rule_summaries:
            if documentation.business_rules:
                rows = [
                    [
                        rule.condition,
                        "; ".join(rule.actions),
                        rule.source_node_id or "Not available",
                    ]
                    for rule in documentation.business_rules
                ]
                return self._markdown_table(
                    ["Condition", "Effect", "Source nodes"],
                    rows,
                )
            return ["No business rules were parsed from source.", ""]
        return self._markdown_table(
            [
                "Rule ID / name",
                "Category",
                "Condition",
                "Effect",
                "Applies to",
                "Occurrences",
                "Source nodes",
                "Provenance",
            ],
            [
                [
                    f"{rule.id} — {rule.name}",
                    rule.category,
                    rule.condition,
                    "; ".join(rule.actions) or "No action specified",
                    ", ".join(rule.applies_to) or "No scenario association derived",
                    str(rule.occurrences),
                    ", ".join(rule.source_node_ids),
                    "Declared condition/effect; inferred grouping/category",
                ]
                for rule in documentation.rule_summaries
            ],
        )

    def _render_transformation_summary(
        self,
        documentation: Documentation,
    ) -> list[str]:
        metrics = documentation.transformation_metrics
        rows = [
            ("Total mappings", str(metrics.total)),
            ("Unique mappings", str(metrics.unique)),
            ("Direct", str(metrics.direct)),
            ("Formula", str(metrics.formula)),
            ("Conditional", str(metrics.conditional)),
            ("Derived", str(metrics.derived)),
            ("Collection", str(metrics.collection)),
            ("Filtered", str(metrics.filtered)),
            ("Unsupported", str(metrics.unsupported)),
        ]
        lines = ["### Transformation Metrics", ""]
        lines.extend(self._markdown_table(["Metric", "Count"], [list(row) for row in rows]))
        lines.extend(["### Key Data Transformations", ""])
        if not documentation.transformation_groups:
            lines.extend(["No mappings were parsed from source.", ""])
        else:
            group_rows = [
                [
                    group.name,
                    str(sum(item.occurrences for item in group.items)),
                    ", ".join(
                        dict.fromkeys(item.classification for item in group.items)
                    ),
                    ", ".join(
                        dict.fromkeys(
                            node_id
                            for item in group.items
                            for node_id in item.source_node_ids
                        )
                    ),
                    "Declared mappings; inferred grouping/classification",
                ]
                for group in documentation.transformation_groups
            ]
            lines.extend(
                self._markdown_table(
                    [
                        "Semantic group",
                        "Mappings",
                        "Types",
                        "Source nodes",
                        "Provenance",
                    ],
                    group_rows,
                )
            )
            for group in documentation.transformation_groups:
                if not group.items:
                    continue
                lines.append(f"**{self._escape(group.name)} examples:**")
                lines.append("")
                for item in group.items[:2]:
                    details = (
                        f"`{self._escape(item.source_path)}` → "
                        f"`{self._escape(item.target_path)}` "
                        f"({item.classification}, inferred classification)"
                    )
                    if item.expression:
                        details += f" — `{self._escape(item.expression)}`"
                    lines.append(f"- {details}")
                lines.append("")
        all_items = [
            item
            for group in documentation.transformation_groups
            for item in group.items
        ]
        branch_sets = [
            {branch_id for branch_id in item.branch_ids if branch_id != "common"}
            for item in all_items
        ]
        common_items = [
            item
            for item, branches in zip(all_items, branch_sets)
            if "common" in item.branch_ids or len(branches) > 1
        ]
        override_items = [
            (item, branches)
            for item, branches in zip(all_items, branch_sets)
            if branches and "common" not in item.branch_ids and len(branches) <= 1
        ]
        lines.extend(["### Common Canonical Mappings", ""])
        if common_items:
            lines.extend(
                self._mapping_comparison_table(
                    common_items,
                    ["Common/shared branch mapping"],
                )
            )
        else:
            lines.extend(["No common mapping baseline was established.", ""])
        lines.extend(["### Branch Overrides / Diffs", ""])
        if override_items:
            lines.extend(
                self._mapping_comparison_table(
                    [item for item, _ in override_items],
                    [
                        ", ".join(sorted(branches))
                        for _, branches in override_items
                    ],
                )
            )
        else:
            lines.extend(["No branch-specific mapping overrides were parsed.", ""])
        lines.extend(["### Transformation Hotspots", ""])
        if metrics.hotspots:
            lines.extend(f"- {self._escape(item)}" for item in metrics.hotspots)
            lines.append("")
        else:
            lines.extend(["No complex transformation hotspots were detected.", ""])
        return lines

    def _mapping_comparison_table(
        self,
        items: list[TransformationItem],
        branches: list[str],
    ) -> list[str]:
        return self._markdown_table(
            [
                "Branch",
                "Source",
                "Target",
                "Repeats over",
                "Transformation",
                "Source nodes",
            ],
            [
                [
                    branch,
                    item.source_path,
                    item.target_path,
                    item.repeats_over or "—",
                    item.expression or item.classification,
                    ", ".join(item.source_node_ids),
                ]
                for item, branch in zip(items, branches)
            ],
        )

    def _render_dependencies(
        self,
        documentation: Documentation,
    ) -> list[str]:
        if not documentation.dependencies:
            return ["No dependencies were parsed from source.", ""]
        node_by_id = {
            step.node_id: step
            for step in self._flatten_steps(documentation.processing_flow)
        }
        rows = []
        for dependency in documentation.dependencies:
            operations = [
                node_by_id[node_id].operation
                for node_id in dependency.source_node_ids
                if node_id in node_by_id and node_by_id[node_id].operation
            ]
            rows.append(
                [
                    dependency.name,
                    "Platform component"
                    if dependency.category == "platform"
                    else "External service",
                    "Connector referenced by parsed steps",
                    ", ".join(dict.fromkeys(operations))
                    or "Not available from source",
                    "Endpoint/authentication not available in the parsed contract",
                    ", ".join(dependency.source_node_ids),
                    "Declared connector usage",
                ]
            )
        return self._markdown_table(
            [
                "Dependency",
                "Type",
                "Purpose",
                "Operation",
                "Configuration",
                "Source nodes",
                "Provenance",
            ],
            rows,
        )

    def _render_error_decisions(
        self,
        documentation: Documentation,
    ) -> list[str]:
        if not documentation.error_decisions:
            return [
                "No source-backed business-failure or runtime Catch decision "
                "could be derived.",
                "",
            ]
        rows = [
            [
                decision.situation,
                decision.detection,
                decision.behavior,
                decision.retry,
                decision.final_response,
                ", ".join(decision.source_node_ids),
                decision.provenance.title(),
            ]
            for decision in documentation.error_decisions
        ]
        return self._markdown_table(
            [
                "Situation",
                "Detection",
                "Behavior",
                "Retry",
                "Final response",
                "Source nodes",
                "Provenance",
            ],
            rows,
        )

    def _render_retry_policy(
        self,
        documentation: Documentation,
    ) -> list[str]:
        lines = ["### Retry Policy", ""]
        if not documentation.error_handling:
            return lines + ["Retry configuration not present in source.", ""]
        rows = []
        for handling in documentation.error_handling:
            retry = handling.retry
            if retry.enabled:
                interval = str(retry.interval)
                if retry.interval_unit:
                    interval += f" {retry.interval_unit}"
                else:
                    interval += " (unit not present in source)"
                attempts = f"Up to {retry.max_attempts}"
                state = "Enabled"
            elif retry.configured:
                state = "Configured but disabled"
                attempts = "0 or disabled"
                interval = (
                    str(retry.interval)
                    if retry.interval
                    else "Not specified"
                )
            else:
                state = "Not present in source"
                attempts = "Not present in source"
                interval = "Not present in source"
            rows.append(
                [
                    state,
                    attempts,
                    interval,
                    handling.scope_node_id,
                    ", ".join(handling.source_node_ids)
                    or handling.scope_node_id,
                ]
            )
        lines.extend(
            self._markdown_table(
                ["Status", "Maximum attempts", "Interval", "Scope", "Source nodes"],
                rows,
            )
        )
        lines.append(
            "Business-level response conditions and runtime retry configuration "
            "are documented separately; a business failure does not imply a retry."
        )
        lines.append("")
        return lines

    def _render_response_contract(
        self,
        documentation: Documentation,
    ) -> list[str]:
        if not documentation.responses:
            return ["Response schemas are not present in source.", ""]
        lines: list[str] = []
        for response in documentation.responses:
            lines.extend(
                [
                    f"### HTTP {response.status_code} — "
                    f"{self._escape(response.type.title())}",
                    "",
                ]
            )
            decisions = [
                decision
                for decision in documentation.error_decisions
                if f"HTTP {response.status_code}" in decision.final_response
            ]
            condition = (
                "; ".join(decision.detection for decision in decisions)
                if decisions
                else "Decision condition not mapped to this response in source"
            )
            lines.extend([f"**Condition:** {self._escape(condition)}", ""])
            rows: list[list[str]] = []
            for field, details in response.body.items():
                data_type = (
                    details.get("data_type", "Not specified")
                    if isinstance(details, dict)
                    else "Not specified"
                )
                matches = [
                    flow
                    for flow in documentation.data_flows
                    if flow.target.path == field
                    or flow.target.path.endswith(f".{field}")
                ]
                source = "; ".join(
                    f"{flow.source.path} [Node: {flow.source.node_id}]"
                    for flow in matches
                ) or "Source mapping not present"
                expression = "; ".join(
                    flow.transformation.expression or flow.transformation.type
                    for flow in matches
                ) or "Not present in source"
                rows.append(
                    [
                        field,
                        str(data_type),
                        ", ".join(
                            str(value)
                            for value in details.get("allowed_values", [])
                        )
                        if isinstance(details, dict)
                        and details.get("allowed_values")
                        else "Not present in schema",
                        source,
                        expression,
                        "Declared schema; mapping source observed",
                    ]
                )
            lines.extend(
                self._markdown_table(
                    [
                        "Field",
                        "Type",
                        "Routing values",
                        "Source",
                        "Transformation",
                        "Provenance",
                    ],
                    rows,
                )
            )
            example = {
                normalize_workato_display_text(field): (
                    "[REDACTED]"
                    if _SENSITIVE_FIELD_NAME.search(field)
                    else self._response_example_value(details)
                )
                for field, details in response.body.items()
            }
            if example:
                lines.extend(
                    [
                        "**Illustrative JSON example** (type-based placeholders, "
                        "not observed runtime values):",
                        "",
                        "```json",
                        json.dumps(example, ensure_ascii=False, indent=2),
                        "```",
                        "",
                    ]
                )
            if response.source_node_id:
                lines.append(
                    f"Response schema source: `{self._escape(response.source_node_id)}`."
                )
                lines.append("")
        return lines

    @staticmethod
    def _response_example_value(details: object) -> object:
        if isinstance(details, dict):
            allowed_values = details.get("allowed_values")
            if isinstance(allowed_values, list) and allowed_values:
                example = allowed_values[0]
                if isinstance(example, str):
                    return redact_source_text(example) or ""
                return example
        data_type = (
            str(details.get("data_type", "")).casefold()
            if isinstance(details, dict)
            else ""
        )
        if data_type in {"string", "date", "datetime", "date_time"}:
            return (
                "YYYY-MM-DD"
                if data_type in {"date", "datetime", "date_time"}
                else "<string>"
            )
        if data_type in {"number", "integer", "float", "decimal"}:
            return 0
        if data_type in {"boolean", "bool"}:
            return False
        if data_type in {"array", "list"}:
            return []
        if data_type in {"object", "hash"}:
            return {}
        return None

    def _render_variables(self, documentation: Documentation) -> list[str]:
        if not documentation.variables_constants:
            return ["No variables or declared constants were extracted.", ""]
        return self._markdown_table(
            [
                "Name",
                "Value",
                "Purpose",
                "Set from",
                "Used by",
                "Provenance",
                "Source nodes",
            ],
            [
                [
                    item.name,
                    item.value or "Not available from source",
                    item.purpose,
                    item.set_from,
                    ", ".join(item.used_by) or "No uses parsed",
                    item.provenance.title(),
                    ", ".join(item.source_node_ids),
                ]
                for item in documentation.variables_constants
            ],
        )

    def _render_gaps(self, documentation: Documentation) -> list[str]:
        lines: list[str] = []
        if documentation.documentation_gaps:
            lines.extend(
                self._markdown_table(
                    [
                        "Gap",
                        "Impact",
                        "Affected area",
                        "Recommended follow-up",
                        "Source nodes",
                    ],
                    [
                        [
                            gap.gap,
                            gap.impact,
                            gap.affected_area,
                            gap.recommended_follow_up,
                            ", ".join(gap.source_node_ids)
                            or "Not available from source",
                        ]
                        for gap in documentation.documentation_gaps
                    ],
                )
            )
        else:
            lines.extend(["No documentation gaps detected by current checks.", ""])
        lines.extend(["### Unsupported or Partially Parsed Steps", ""])
        unsupported = [
            step
            for step in self._flatten_steps(documentation.processing_flow)
            if step.type == "unsupported" or step.coverage_reason
        ]
        if not unsupported:
            lines.extend(["No unsupported constructs were detected.", ""])
            return lines
        lines.extend(
            self._markdown_table(
                [
                    "Step type",
                    "Location",
                    "Scenario",
                    "Available metadata / reason",
                    "Impact",
                ],
                [
                    [
                        step.type,
                        f"Step {step.sequence}: {step.name} "
                        f"[Node: {step.node_id}]"
                        + (f" (UUID: {step.uuid})" if step.uuid else ""),
                        ", ".join(
                            scenario.name
                            for scenario in documentation.scenarios
                            if step.node_id in scenario.source_node_ids
                        )
                        or "Scenario not identified",
                        step.coverage_reason or "Unsupported step structure",
                        "May affect flow interpretation",
                    ]
                    for step in unsupported
                ],
            )
        )
        lines.append(
            "Documentation may be incomplete where unsupported steps affect processing behavior."
        )
        lines.append("")
        return lines

    def _render_static_findings(
        self,
        documentation: Documentation,
    ) -> list[str]:
        if not documentation.static_findings:
            return [
                "No static mapping anomalies were detected by current checks.",
                "These heuristic checks do not prove that mappings are correct.",
                "",
            ]
        lines = self._markdown_table(
            ["Severity", "Category", "Potential issue", "Evidence", "Source nodes"],
            [
                [
                    finding.severity,
                    finding.category,
                    finding.finding,
                    finding.evidence,
                    ", ".join(finding.source_node_ids),
                ]
                for finding in documentation.static_findings
            ],
        )
        lines.extend(
            [
                "Static-analysis heuristics are review prompts, not confirmed bugs.",
                "",
            ]
        )
        return lines

    def _render_developer_insights(
        self,
        documentation: Documentation,
        analysis: AIAnalysis | None,
        ai_error: str | None,
    ) -> list[str]:
        if ai_error:
            return [
                f"AI analysis was rejected: {self._escape(ai_error)}",
                "Deterministic documentation is still available; retry AI "
                "analysis or disable AI for this request.",
                "",
            ]
        if documentation.developer_insights:
            rows = [
                [
                    insight.category,
                    insight.severity,
                    insight.summary,
                    ", ".join(insight.source_node_ids)
                    or "No node reference returned",
                    insight.provenance.title(),
                ]
                for insight in documentation.developer_insights
            ]
            return self._markdown_table(
                ["Category", "Severity", "Insight", "Source nodes", "Provenance"],
                rows,
            )
        if analysis is not None and analysis.insights:
            return self._markdown_table(
                ["Category", "Severity", "Insight", "Source nodes"],
                [
                    [
                        insight.category,
                        insight.severity,
                        insight.summary,
                        ", ".join(insight.source_node_ids),
                    ]
                    for insight in analysis.insights
                ],
            )
        return [
            "No source-cited AI developer insights were returned. "
            "Deterministic findings remain available in this report.",
            "",
        ]

    def _render_quality(self, documentation: Documentation) -> list[str]:
        return self._markdown_table(
            ["Area", "Status", "Confidence"],
            [
                [item.area, item.status, item.confidence]
                for item in documentation.quality
            ],
        )

    def _render_metrics(self, documentation: Documentation) -> list[str]:
        metrics = documentation.metrics.model_dump()
        return self._markdown_table(
            ["Metric", "Count"],
            [
                (name.replace("_", " ").title(), str(value))
                for name, value in metrics.items()
            ],
        )

    def _render_change_impact(self, documentation: Documentation) -> list[str]:
        if not documentation.change_impact:
            return ["No change-impact candidates were derived from observed input usage.", ""]
        return self._markdown_table(
            [
                "Input / field",
                "Scenarios",
                "Mappings",
                "Response fields",
                "Rules",
                "Impact",
                "Source nodes",
            ],
            [
                [
                    item.item,
                    str(item.used_by_scenarios),
                    str(item.used_by_mappings),
                    str(item.used_by_response_fields),
                    str(item.used_by_rules),
                    item.impact,
                    ", ".join(item.source_node_ids),
                ]
                for item in documentation.change_impact
            ],
        )

    def _render_detailed_flow(
        self,
        documentation: Documentation,
    ) -> list[str]:
        lines = [
            "<details>",
            "<summary>Expand full parsed step tree and detailed flow diagram</summary>",
            "",
        ]
        if documentation.processing_flow:
            for step in documentation.processing_flow:
                self._render_step(
                    step,
                    lines,
                    depth=0,
                    provider_names={
                        dependency.provider: dependency.name
                        for dependency in documentation.dependencies
                        if dependency.provider
                    },
                )
        else:
            lines.append("No processing steps were parsed from source.")
        lines.append("")
        lines.append("### Detailed Flow Diagram")
        lines.append("")
        lines.extend(self._render_diagram(documentation.flow_diagram))
        lines.extend(["</details>", ""])
        return lines

    def _render_complete_mappings(
        self,
        documentation: Documentation,
    ) -> list[str]:
        groups = documentation.transformation_groups
        if not groups and documentation.data_flows:
            lines = [
                "Mapping data was parsed but semantic grouping was unavailable.",
                "",
            ]
            lines.extend(self._render_data_flows(documentation.data_flows, {}))
            return lines
        if not groups:
            return ["No field mappings were parsed from source.", ""]
        lines = [
            "<details>",
            "<summary>Expand complete source-to-target mapping appendix</summary>",
            "",
        ]
        for group in groups:
            lines.extend(
                [
                    f"### {self._escape(group.name)}",
                    "",
                    "| Source | Target | Repeats over | Branches | Classification | Exact expression | Occurrences | Source nodes | Provenance |",
                    "| --- | --- | --- | --- | --- | --- | ---: | --- | --- |",
                ]
            )
            for item in group.items:
                lines.append(
                    "| "
                    f"`{self._table_cell(item.source_path)}` | "
                    f"`{self._table_cell(item.target_path)}` | "
                    f"{self._table_cell(item.repeats_over or '—')} | "
                    f"{self._table_cell(', '.join(item.branch_ids))} | "
                    f"{item.classification} | "
                    f"`{self._table_cell(item.expression or 'Direct mapping')}` | "
                    f"{item.occurrences} | "
                    f"{self._table_cell(', '.join(item.source_node_ids))} | "
                    "Declared mapping; inferred classification |"
                )
            lines.append("")
        lines.extend(["</details>", ""])
        return lines

    @staticmethod
    def _flatten_steps(
        steps: list[ProcessingStep],
    ) -> list[ProcessingStep]:
        flattened: list[ProcessingStep] = []
        for step in steps:
            flattened.append(step)
            flattened.extend(MarkdownRenderer._flatten_steps(step.children))
        return flattened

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
        lines.append(
            f"{indent}- **Step {step.sequence} — "
            f"{self._escape(type_label)}:** {description}"
        )
        lines[-1] += f" [Node: `{self._escape(step.node_id)}`]"
        if step.uuid and (step.type == "unsupported" or step.coverage_reason):
            lines[-1] += f" (UUID: `{self._escape(step.uuid)}`)"
        if step.condition:
            lines.append(
                f"{indent}  - **Condition:** {self._escape(step.condition)}"
            )
        if step.coverage_reason:
            lines.append(
                f"{indent}  - **Parser coverage:** "
                f"{self._escape(step.coverage_reason)}"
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
        value = normalize_workato_display_text(
            redact_source_text(value) or ""
        )
        return (
            html.escape(value, quote=False)
            .replace("\\", "\\\\")
            .replace("`", "\\`")
            .replace("\n", " ")
            .replace("\r", " ")
        )

    @classmethod
    def _escape_table_cell(cls, value: str) -> str:
        return cls._escape(value).replace("|", "\\|")
