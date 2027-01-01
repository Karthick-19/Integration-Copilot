import re
from collections import Counter
from typing import Any

from app.models.contract import SourceContract
from app.models.data_flow import DataFlow
from app.models.node import Node

from .sections import (
    ArchitectureSummary,
    ChangeImpact,
    DocumentationGap,
    DocumentationMetrics,
    ErrorDecision,
    InputContractSummary,
    MappingClassification,
    ObservedInputField,
    QualityArea,
    RuleSummary,
    Scenario,
    TransformationGroup,
    TransformationItem,
    TransformationMetrics,
    VariableConstant,
)
from .safety import redact_source_text

_INPUT_PREFIXES = ("body.", "request.", "input.", "payload.", "$.body.")
_SENSITIVE_NAME = re.compile(
    r"(?:api[_-]?key|access[_-]?key|token|secret|password|credential|"
    r"authorization|private[_-]?key)",
    re.IGNORECASE,
)
_LIST_INDEX = re.compile(r"\[\s*\d+\s*\]")
_ROLE_TOKENS = {
    "buyer": {"buyer", "customer"},
    "seller": {"seller", "supplier"},
}


class DocumentationAnalyzer:
    """Derive compact, traceable documentation facts from a source contract."""

    def analyze(self, contract: SourceContract) -> dict[str, Any]:
        nodes = self._flatten(contract.nodes)
        scenarios = self._scenarios(contract.nodes)
        rule_summaries = self._rule_summaries(
            contract.business_rules,
            scenarios,
        )
        observed_inputs = self._observed_inputs(contract)
        input_contract = InputContractSummary(
            declared_fields=contract.trigger.inputs,
            observed_fields=observed_inputs,
            authoritative_schema_available=bool(contract.trigger.inputs),
        )
        transformation_groups, transformation_metrics = (
            self._transformations(contract.data_flows)
        )
        variables_constants = self._variables_constants(
            nodes,
            contract.data_flows,
            contract.business_rules,
        )
        error_decisions = self._error_decisions(contract, nodes)
        gaps = self._gaps(
            contract,
            nodes,
            observed_inputs,
            transformation_groups,
        )
        metrics = self._metrics(
            contract,
            nodes,
            scenarios,
            rule_summaries,
            transformation_metrics,
        )
        quality = self._quality(
            contract,
            scenarios,
            observed_inputs,
            transformation_groups,
            nodes,
        )
        architecture = self._architecture(contract, nodes)
        return {
            "at_a_glance": self._at_a_glance(
                contract,
                scenarios,
                quality,
            ),
            "architecture": architecture,
            "scenarios": scenarios,
            "input_contract": input_contract,
            "rule_summaries": rule_summaries,
            "transformation_groups": transformation_groups,
            "transformation_metrics": transformation_metrics,
            "variables_constants": variables_constants,
            "error_decisions": error_decisions,
            "documentation_gaps": gaps,
            "quality": quality,
            "static_findings": self._static_findings(contract.data_flows),
            "metrics": metrics,
            "change_impact": self._change_impact(
                contract,
                scenarios,
                observed_inputs,
                rule_summaries,
            ),
        }

    @staticmethod
    def _flatten(nodes: list[Node]) -> list[Node]:
        flattened: list[Node] = []
        for node in nodes:
            flattened.append(node)
            flattened.extend(DocumentationAnalyzer._flatten(node.children))
        return flattened

    def _scenarios(self, nodes: list[Node]) -> list[Scenario]:
        candidates: list[tuple[dict[str, str], list[str], list[str]]] = []

        def visit(
            siblings: list[Node],
            inherited: dict[str, str],
            source_ids: list[str],
        ) -> None:
            for node in siblings:
                values = dict(inherited)
                current_source_ids = list(source_ids)
                if node.condition is not None:
                    for rule in node.condition.rules:
                        if rule.operator not in {"equals", "="}:
                            continue
                        if rule.right is None or not rule.left:
                            continue
                        values[rule.left] = str(rule.right).strip("\"'")
                    if node.id not in current_source_ids:
                        current_source_ids.append(node.id)
                    if (
                        len(values) >= 2
                        and not self._has_condition_descendant(node.children)
                    ):
                        candidates.append(
                            (
                                values,
                                current_source_ids,
                                self._step_names(node.children),
                            )
                        )
                visit(node.children, values, current_source_ids)

        visit(nodes, {}, [])
        if len(candidates) < 2:
            return []

        dimensions = {
            path
            for path, values in self._dimension_values(candidates).items()
            if len(values) > 1
        }
        if len(dimensions) < 2:
            return []

        grouped: dict[tuple[tuple[str, str], ...], dict[str, Any]] = {}
        for values, source_ids, processing_path in candidates:
            relevant = {
                path: value for path, value in values.items()
                if path in dimensions
            }
            if len(relevant) < 2:
                continue
            signature = tuple(sorted(relevant.items()))
            entry = grouped.get(signature)
            if entry is None:
                grouped[signature] = {
                    "values": relevant,
                    "source_ids": list(source_ids),
                    "processing_path": processing_path,
                    "occurrences": 1,
                }
            else:
                entry["occurrences"] += 1
                entry["source_ids"].extend(source_ids)
                if not entry["processing_path"]:
                    entry["processing_path"] = processing_path

        if len(grouped) < 2:
            return []

        paths = [
            tuple(item["processing_path"])
            for item in grouped.values()
            if item["processing_path"]
        ]
        shared_pipeline = bool(paths) and len(set(paths)) == 1
        scenarios: list[Scenario] = []
        for signature, entry in sorted(grouped.items()):
            values = entry["values"]
            condition = " AND ".join(
                f"{path} = {value}" for path, value in signature
            )
            name = " / ".join(
                f"{self._field_label(path)}: {value}"
                for path, value in signature
            )
            scenarios.append(
                Scenario(
                    name=redact_source_text(name) or "",
                    condition=redact_source_text(condition) or "",
                    source_node_ids=sorted(set(entry["source_ids"])),
                    processing_path=entry["processing_path"],
                    uses_common_pipeline=shared_pipeline,
                    occurrences=entry["occurrences"],
                    provenance="inferred",
                )
            )
        return scenarios

    @staticmethod
    def _dimension_values(
        candidates: list[tuple[dict[str, str], list[str], list[str]]],
    ) -> dict[str, set[str]]:
        values: dict[str, set[str]] = {}
        for candidate, _, _ in candidates:
            for path, value in candidate.items():
                values.setdefault(path, set()).add(value)
        return values

    @classmethod
    def _has_condition_descendant(cls, nodes: list[Node]) -> bool:
        return any(
            node.condition is not None
            or cls._has_condition_descendant(node.children)
            for node in nodes
        )

    @classmethod
    def _step_names(cls, nodes: list[Node]) -> list[str]:
        names: list[str] = []
        for node in nodes:
            if node.type not in {"condition", "try", "catch"}:
                name = node.label or node.operation or node.type
                if name:
                    names.append(name.replace("_", " ").strip())
            names.extend(cls._step_names(node.children))
        return names

    def _rule_summaries(
        self,
        rules: list[Any],
        scenarios: list[Scenario],
    ) -> list[RuleSummary]:
        grouped: dict[tuple[str, tuple[str, ...]], RuleSummary] = {}
        for rule in rules:
            condition_key = " ".join(rule.condition.casefold().split())
            actions = list(rule.actions)
            key = (condition_key, tuple(sorted(action.casefold() for action in actions)))
            source_id = rule.source_node_id or rule.id
            existing = grouped.get(key)
            if existing is None:
                grouped[key] = RuleSummary(
                    id=f"R-{len(grouped) + 1:02d}",
                    name=self._rule_name(rule.condition, actions),
                    condition=redact_source_text(rule.condition) or "",
                    actions=[
                        redact_source_text(action) or ""
                        for action in actions
                    ],
                    category=self._rule_category(rule.condition, actions),
                    applies_to=[
                        scenario.name
                        for scenario in scenarios
                        if source_id in scenario.source_node_ids
                    ],
                    source_node_ids=[source_id] if source_id else [],
                    provenance="inferred",
                )
                continue
            existing.occurrences += 1
            if source_id and source_id not in existing.source_node_ids:
                existing.source_node_ids.append(source_id)
        return list(grouped.values())

    @staticmethod
    def _rule_name(condition: str, actions: list[str]) -> str:
        if "requestedformat" in condition.casefold():
            return "Format selection"
        if "success" in condition.casefold() or "error" in condition.casefold():
            return "Response decision"
        if actions:
            return actions[0].replace("_", " ").capitalize()
        return "Conditional rule"

    @staticmethod
    def _rule_category(condition: str, actions: list[str]) -> str:
        normalized = condition.casefold()
        joined_actions = " ".join(actions).casefold()
        if "return_response" in joined_actions or "response" in normalized:
            return "Response decision"
        if any(word in normalized for word in ("valid", "error", "success")):
            return "Validation"
        if any(word in normalized for word in ("format", "profile")):
            return "Configuration/profile selection"
        if any(word in normalized for word in ("type", "scenario", "order")):
            return "Business routing"
        return "Data transformation"

    def _observed_inputs(
        self,
        contract: SourceContract,
    ) -> list[ObservedInputField]:
        found: dict[str, dict[str, set[str]]] = {}

        def add(path: str, node_id: str, usage: str) -> None:
            normalized = self._normalize_input_path(path)
            if normalized is None:
                return
            entry = found.setdefault(
                normalized,
                {"source_ids": set(), "used_by": set()},
            )
            if node_id:
                entry["source_ids"].add(node_id)
            entry["used_by"].add(usage)

        for node in self._flatten(contract.nodes):
            if node.condition is not None:
                for rule in node.condition.rules:
                    add(rule.left, node.id, f"Condition at {node.id}")
        for flow in contract.data_flows:
            add(
                flow.source.path,
                flow.source.node_id,
                f"Mapping to {flow.target.path}",
            )

        return [
            ObservedInputField(
                path=path,
                source_node_ids=sorted(entry["source_ids"]),
                used_by=sorted(entry["used_by"]),
            )
            for path, entry in sorted(found.items())
        ]

    @staticmethod
    def _normalize_input_path(path: str) -> str | None:
        path = path.strip().lstrip("$")
        if path.startswith("."):
            path = path[1:]
        if (
            not path.casefold().startswith(_INPUT_PREFIXES)
            or _SENSITIVE_NAME.search(path)
        ):
            return None
        path = path.replace(".current_item", "[each item]")
        return path.rstrip(".")

    def _transformations(
        self,
        flows: list[DataFlow],
    ) -> tuple[list[TransformationGroup], TransformationMetrics]:
        groups: dict[str, dict[tuple[str, str, str, str], TransformationItem]] = {}
        classifications: Counter[str] = Counter()
        hotspots: list[str] = []
        unique_signatures: set[tuple[str, str, str, str, str]] = set()

        for flow in flows:
            classification = self._classify_mapping(flow)
            expression = self._redact(flow.transformation.expression)
            group_name = self._semantic_group(flow)
            mapping_signature = (
                flow.source.path,
                flow.target.path,
                classification,
                expression or "",
            )
            group = groups.setdefault(group_name, {})
            item = group.get(mapping_signature)
            if item is None:
                item = TransformationItem(
                    source_path=flow.source.path,
                    target_path=flow.target.path,
                    classification=classification,
                    expression=expression,
                    repeats_over=self._repeats_over(
                        flow.source.path,
                        flow.target.path,
                    ),
                    branch_ids=[flow.branch_id],
                    source_node_ids=sorted(
                        {flow.source.node_id, flow.target.node_id} - {""}
                    ),
                    occurrences=flow.occurrences,
                )
                group[mapping_signature] = item
            else:
                item.occurrences += flow.occurrences
                item.source_node_ids = sorted(
                    set(item.source_node_ids)
                    | {flow.source.node_id, flow.target.node_id}
                )
                item.branch_ids = sorted(
                    set(item.branch_ids) | {flow.branch_id}
                )
            classifications[classification] += flow.occurrences
            unique_signatures.add(
                (
                    group_name,
                    flow.source.path,
                    flow.target.path,
                    classification,
                    expression or "",
                )
            )
            if (
                classification in {"Formula", "Conditional", "Collection", "Filtered"}
                or len(flow.transformation.expression or "") > 160
            ):
                detail = (
                    f"{flow.target.path} ({classification}, "
                    f"node {flow.target.node_id})"
                )
                if detail not in hotspots:
                    hotspots.append(detail)

        order = {
            "Invoice Header": 0,
            "Supplier": 1,
            "Buyer": 2,
            "Payment": 3,
            "Tax": 4,
            "Invoice Lines": 5,
            "Allowances/Charges": 6,
            "Custom Fields": 7,
            "Credit Note References": 8,
            "Response Mapping": 9,
            "Document Metadata": 10,
        }
        result = [
            TransformationGroup(name=name, items=list(items.values()))
            for name, items in sorted(
                groups.items(),
                key=lambda entry: (order.get(entry[0], 20), entry[0]),
            )
        ]
        total = sum(flow.occurrences for flow in flows)
        metrics = TransformationMetrics(
            total=total,
            unique=len(unique_signatures),
            direct=classifications["Direct"],
            formula=classifications["Formula"],
            conditional=classifications["Conditional"],
            derived=classifications["Derived"],
            collection=classifications["Collection"],
            filtered=classifications["Filtered"],
            unsupported=classifications["Unsupported"],
            hotspots=hotspots[:20],
        )
        return result, metrics

    @staticmethod
    def _static_findings(flows: list[DataFlow]) -> list[dict[str, Any]]:
        findings: list[dict[str, Any]] = []
        case_variants: dict[str, dict[str, set[str]]] = {}
        seen: set[tuple[str, str, str]] = set()

        for flow in flows:
            source = flow.source.path.casefold()
            target = flow.target.path.casefold()
            source_ids = sorted(
                {flow.source.node_id, flow.target.node_id} - {""}
            )
            evidence = f"{flow.source.path} → {flow.target.path}"

            source_roles = {
                role
                for role, markers in _ROLE_TOKENS.items()
                if any(marker in source for marker in markers)
            }
            target_roles = {
                role
                for role, markers in _ROLE_TOKENS.items()
                if any(marker in target for marker in markers)
            }
            if source_roles and target_roles and source_roles != target_roles:
                key = ("Role mismatch", flow.source.path, flow.target.path)
                if key not in seen:
                    findings.append(
                        {
                            "category": "Mapping review",
                            "severity": "MEDIUM",
                            "finding": (
                                "Source and target paths refer to different "
                                "business-party roles; verify this mapping."
                            ),
                            "evidence": evidence,
                            "source_node_ids": source_ids,
                        }
                    )
                    seen.add(key)

            if _LIST_INDEX.search(f"{flow.source.path} {flow.target.path}"):
                key = ("Hard-coded list index", flow.source.path, flow.target.path)
                if key not in seen:
                    findings.append(
                        {
                            "category": "List indexing",
                            "severity": "LOW",
                            "finding": (
                                "A fixed list index is used; verify that the "
                                "mapping remains valid when list ordering changes."
                            ),
                            "evidence": evidence,
                            "source_node_ids": source_ids,
                        }
                    )
                    seen.add(key)

            if "customefields" in source or "customefields" in target:
                key = ("Source typo", flow.source.path, flow.target.path)
                if key not in seen:
                    findings.append(
                        {
                            "category": "Naming",
                            "severity": "LOW",
                            "finding": (
                                "The source contains `customefields` "
                                "(possible spelling issue); confirm the key."
                            ),
                            "evidence": evidence,
                            "source_node_ids": source_ids,
                        }
                    )
                    seen.add(key)

            variants = case_variants.setdefault(target, {})
            variants.setdefault(flow.target.path, set()).update(source_ids)

        for variants in case_variants.values():
            if len(variants) < 2:
                continue
            paths = sorted(variants)
            findings.append(
                {
                    "category": "Schema drift",
                    "severity": "LOW",
                    "finding": (
                        "Target keys differ only by letter case; verify "
                        "whether the schema treats them as distinct fields."
                    ),
                    "evidence": ", ".join(paths),
                    "source_node_ids": sorted(
                        {
                            node_id
                            for source_ids in variants.values()
                            for node_id in source_ids
                        }
                    ),
                }
            )
        return findings[:100]

    @staticmethod
    def _repeats_over(source_path: str, target_path: str) -> str | None:
        for path in (source_path, target_path):
            marker = ".current_item"
            if marker in path:
                return path.split(marker, maxsplit=1)[0]
            if "____source" in path:
                return path.split("____source", maxsplit=1)[0].rstrip(".")
        return None

    @staticmethod
    def _classify_mapping(flow: DataFlow) -> MappingClassification:
        kind = flow.transformation.type.casefold()
        expression = (flow.transformation.expression or "").casefold()
        paths = f"{flow.source.path} {flow.target.path}".casefold()
        if "unsupported" in kind or not flow.target.path:
            return "Unsupported"
        if "filter" in kind or any(
            marker in expression for marker in (".select(", ".filter(", "where(")
        ):
            return "Filtered"
        if (
            "collection" in kind
            or "current_item" in paths
            or "____source" in paths
            or "[*]" in paths
        ):
            return "Collection"
        if (
            "conditional" in kind
            or "?" in expression
            or " if " in expression
            or "case(" in expression
        ):
            return "Conditional"
        if "default" in kind:
            return "Default"
        if "derived" in kind:
            return "Derived"
        if kind == "direct" or not expression or kind == "mapping":
            return "Direct"
        return "Formula"

    @staticmethod
    def _semantic_group(flow: DataFlow) -> str:
        path = f"{flow.source.path} {flow.target.path}".casefold()
        groups = (
            (("supplier", "seller"), "Supplier"),
            (("buyer", "customer"), "Buyer"),
            (("payment", "iban", "bic", "payee"), "Payment"),
            (("tax", "vat"), "Tax"),
            (("line", "item", "position"), "Invoice Lines"),
            (("allowance", "charge", "discount"), "Allowances/Charges"),
            (("customfield", "custom_field"), "Custom Fields"),
            (("creditnote", "credit_note", "reference"), "Credit Note References"),
            (("response", "error", "status"), "Response Mapping"),
            (("invoice", "document"), "Invoice Header"),
            (("format", "profile", "metadata"), "Document Metadata"),
        )
        for markers, group_name in groups:
            if any(marker in path for marker in markers):
                return group_name
        return f"Step {flow.target.node_id}"

    @classmethod
    def _redact(cls, value: str | None) -> str | None:
        return redact_source_text(value)

    def _variables_constants(
        self,
        nodes: list[Node],
        flows: list[DataFlow],
        rules: list[Any],
    ) -> list[VariableConstant]:
        result: dict[str, VariableConstant] = {}
        for node in nodes:
            operation = (node.operation or node.provider or "").casefold()
            if "variable" not in operation and "declare" not in operation:
                continue
            name = self._find_value(
                node.inputs,
                {"variable_name", "name", "variable", "key"},
            )
            if not isinstance(name, str) or not name.strip():
                continue
            name = name.strip()
            if _SENSITIVE_NAME.search(name):
                continue
            value = self._find_value(
                node.inputs,
                {"default_value", "initial_value", "value"},
            )
            safe_value = self._safe_literal(value)
            set_from = "Literal value" if safe_value is not None else "Not available from source"
            if isinstance(value, str) and ("_dp(" in value or "#{" in value):
                set_from = "Datapill/formula"
                safe_value = self._redact(value)
            uses = [
                flow.target.node_id
                for flow in flows
                if name.casefold() in (
                    flow.source.path + " " + flow.target.path
                    + " " + (flow.transformation.expression or "")
                ).casefold()
            ]
            uses.extend(
                rule.source_node_id or rule.id
                for rule in rules
                if name.casefold() in rule.condition.casefold()
                or any(name.casefold() in action.casefold() for action in rule.actions)
            )
            result[name] = VariableConstant(
                name=name,
                value=safe_value,
                value_type=type(value).__name__ if value is not None else None,
                purpose="Purpose not available from source",
                set_from=set_from,
                used_by=sorted(set(uses)),
                source_node_ids=[node.id],
            )
        return list(result.values())

    @staticmethod
    def _find_value(value: Any, keys: set[str]) -> Any:
        if isinstance(value, dict):
            for key, item in value.items():
                if key.casefold() in keys:
                    return item
            for item in value.values():
                found = DocumentationAnalyzer._find_value(item, keys)
                if found is not None:
                    return found
        elif isinstance(value, list):
            for item in value:
                found = DocumentationAnalyzer._find_value(item, keys)
                if found is not None:
                    return found
        return None

    @classmethod
    def _safe_literal(cls, value: Any) -> str | None:
        if value is None or isinstance(value, (dict, list)):
            return None
        text = str(value)
        if _SENSITIVE_NAME.search(text):
            return "[REDACTED]"
        redacted = cls._redact(text)
        if redacted != text:
            return redacted
        if len(text) > 160:
            return None
        return text

    def _error_decisions(
        self,
        contract: SourceContract,
        nodes: list[Node],
    ) -> list[ErrorDecision]:
        by_id = {node.id: node for node in nodes}
        decisions: list[ErrorDecision] = []
        for rule in contract.business_rules:
            condition = rule.condition
            normalized = condition.casefold()
            if not any(
                marker in normalized
                for marker in ("success", "error", "failure", "status")
            ):
                continue
            node = by_id.get(rule.source_node_id or rule.id)
            statuses = self._response_statuses([node] if node else [])
            decisions.append(
                ErrorDecision(
                    situation="Application/business-level response decision",
                    detection=redact_source_text(condition) or "",
                    behavior=(
                        redact_source_text("; ".join(rule.actions)) or ""
                        if rule.actions
                        else "No action specified"
                    ),
                    retry="No runtime retry inferred from this business condition",
                    final_response=(
                        ", ".join(f"HTTP {status}" for status in statuses)
                        if statuses
                        else "Not present in source"
                    ),
                    source_node_ids=[rule.source_node_id or rule.id],
                )
            )

        for error in contract.error_handling:
            catch_nodes = [
                by_id[node_id]
                for node_id in error.source_node_ids
                if node_id in by_id and by_id[node_id].type == "catch"
            ]
            retry = error.retry
            if retry.enabled:
                interval = f"; interval {retry.interval}"
                if retry.interval_unit:
                    interval += f" {retry.interval_unit}"
                else:
                    interval += " (unit not present in source)"
                retry_text = f"Enabled; up to {retry.max_attempts} attempts{interval}"
            else:
                retry_text = "Disabled/not configured on this Catch block"
            decisions.append(
                ErrorDecision(
                    situation="Runtime exception / Catch path",
                    detection="Catch block reached",
                    behavior=(
                        "; ".join(error.actions)
                        if error.actions
                        else "Catch behavior not specified"
                    ),
                    retry=retry_text,
                    final_response=(
                        ", ".join(
                            f"HTTP {status}"
                            for status in self._response_statuses(catch_nodes)
                        )
                        or "Not present in source"
                    ),
                    source_node_ids=error.source_node_ids
                    or [error.scope_node_id],
                )
            )
        return decisions

    @classmethod
    def _response_statuses(cls, nodes: list[Node]) -> list[int]:
        statuses: set[int] = set()
        for node in nodes:
            if node.operation == "return_response":
                status = node.inputs.get("http_status_code")
                if isinstance(status, int) and not isinstance(status, bool):
                    statuses.add(status)
                elif isinstance(status, str) and status.isdecimal():
                    statuses.add(int(status))
            statuses.update(cls._response_statuses(node.children))
        return sorted(statuses)

    def _gaps(
        self,
        contract: SourceContract,
        nodes: list[Node],
        observed_inputs: list[ObservedInputField],
        transformation_groups: list[TransformationGroup],
    ) -> list[DocumentationGap]:
        gaps: list[DocumentationGap] = []
        if not contract.trigger.inputs:
            gaps.append(
                DocumentationGap(
                    gap="No authoritative input schema is available in the parsed contract.",
                    impact=(
                        "Input types and requiredness cannot be asserted; "
                        f"{len(observed_inputs)} fields are documented as observed usage only."
                    ),
                    affected_area="Trigger & Input Contract",
                    recommended_follow_up="Provide the exported trigger schema or API contract.",
                    source_node_ids=sorted(
                        {
                            node_id
                            for field in observed_inputs
                            for node_id in field.source_node_ids
                        }
                    ),
                )
            )
        if not contract.integration.description:
            gaps.append(
                DocumentationGap(
                    gap="No business-purpose description is declared.",
                    impact="The report can describe manifest operations but not the business intent.",
                    affected_area="Executive Summary",
                    recommended_follow_up="Add a concise integration description to the recipe.",
                )
            )
        external = [
            dependency
            for dependency in contract.dependencies
            if dependency.category == "external"
        ]
        if external:
            gaps.append(
                DocumentationGap(
                    gap=(
                        "Connection, endpoint, and authentication metadata are "
                        "not represented in the SourceContract."
                    ),
                    impact=(
                        "Dependency names and operations are available, but "
                        "deployment configuration cannot be verified."
                    ),
                    affected_area="Dependencies",
                    recommended_follow_up=(
                        "Extend safe dependency extraction to include non-secret "
                        "connection and endpoint metadata."
                    ),
                    source_node_ids=sorted(
                        {
                            node_id
                            for dependency in external
                            for node_id in dependency.source_node_ids
                        }
                    ),
                )
            )
        unsupported = [node for node in nodes if node.type == "unsupported"]
        if unsupported:
            gaps.append(
                DocumentationGap(
                    gap=f"{len(unsupported)} unsupported Workato step(s) were found.",
                    impact=(
                        "Documentation may be incomplete where these steps "
                        "affect execution or branch interpretation."
                    ),
                    affected_area="Detailed Recipe Flow",
                    recommended_follow_up=(
                        "Review each listed step in the Workato export and extend "
                        "parser support where its behavior is material."
                    ),
                    source_node_ids=[node.id for node in unsupported],
                    provenance="inferred",
                )
            )
        if not contract.data_flows:
            gaps.append(
                DocumentationGap(
                    gap="No source-to-target mappings were parsed.",
                    impact="Transformation behavior cannot be summarized from available mapping data.",
                    affected_area="Data Transformation",
                    recommended_follow_up="Verify mapper structures in the recipe export are supported.",
                )
            )
        if not contract.responses:
            gaps.append(
                DocumentationGap(
                    gap="No response contract was parsed from the manifest.",
                    impact="Status codes and response fields cannot be described authoritatively.",
                    affected_area="Response Contract",
                    recommended_follow_up="Provide response definitions in the exported API trigger.",
                )
            )
        if not transformation_groups and contract.data_flows:
            gaps.append(
                DocumentationGap(
                    gap="Mappings exist but semantic transformation grouping is unavailable.",
                    impact="Mappings are retained in the detailed appendix without semantic summaries.",
                    affected_area="Data Transformation",
                    recommended_follow_up="Review mapping paths and improve semantic classification.",
                    provenance="inferred",
                )
            )
        return gaps

    def _quality(
        self,
        contract: SourceContract,
        scenarios: list[Scenario],
        observed_inputs: list[ObservedInputField],
        transformation_groups: list[TransformationGroup],
        nodes: list[Node],
    ) -> list[QualityArea]:
        unsupported_count = sum(node.type == "unsupported" for node in nodes)
        condition_count = sum(node.condition is not None for node in nodes)
        return [
            QualityArea(
                area="Trigger",
                status=(
                    "Complete"
                    if all(
                        (
                            contract.trigger.type,
                            contract.trigger.provider,
                            contract.trigger.operation,
                        )
                    )
                    else "Partial"
                ),
                confidence="High" if contract.trigger.id else "Low",
            ),
            QualityArea(
                area="Scenario Routing",
                status=(
                    "Complete"
                    if scenarios
                    else ("Partial" if condition_count else "Not Available")
                ),
                confidence="High" if scenarios else "Low",
            ),
            QualityArea(
                area="Business Rules",
                status="Complete" if contract.business_rules else "Not Available",
                confidence="High" if contract.business_rules else "Low",
            ),
            QualityArea(
                area="Input Schema",
                status=(
                    "Complete"
                    if contract.trigger.inputs
                    else ("Partial" if observed_inputs else "Not Available")
                ),
                confidence=(
                    "High"
                    if contract.trigger.inputs
                    else ("Medium" if observed_inputs else "Low")
                ),
            ),
            QualityArea(
                area="Data Transformations",
                status="Complete" if transformation_groups else "Not Available",
                confidence="High" if transformation_groups else "Low",
            ),
            QualityArea(
                area="Dependencies",
                status=(
                    "Complete"
                    if contract.dependencies
                    and all(dependency.source_node_ids for dependency in contract.dependencies)
                    else ("Partial" if contract.dependencies else "Not Available")
                ),
                confidence="Medium" if contract.dependencies else "Low",
            ),
            QualityArea(
                area="Error Handling",
                status="Complete" if contract.error_handling else "Not Available",
                confidence="High" if contract.error_handling else "Low",
            ),
            QualityArea(
                area="Responses",
                status="Complete" if contract.responses else "Not Available",
                confidence="High" if contract.responses else "Low",
            ),
            QualityArea(
                area="Unsupported Steps",
                status="Unsupported" if unsupported_count else "Complete",
                confidence="Medium" if unsupported_count else "High",
            ),
            QualityArea(
                area="AI Interpretation",
                status="Not Available",
                confidence="Low",
            ),
        ]

    def _metrics(
        self,
        contract: SourceContract,
        nodes: list[Node],
        scenarios: list[Scenario],
        rules: list[RuleSummary],
        transformations: TransformationMetrics,
    ) -> DocumentationMetrics:
        return DocumentationMetrics(
            total_steps=len(nodes),
            conditions=sum(node.condition is not None for node in nodes),
            branches=sum(
                len(node.children)
                for node in nodes
                if node.type == "condition"
            ),
            scenarios=len(scenarios),
            business_rules=len(contract.business_rules),
            unique_business_rules=len(rules),
            total_mappings=transformations.total,
            unique_mappings=transformations.unique,
            external_dependencies=sum(
                dependency.category == "external"
                for dependency in contract.dependencies
            ),
            unsupported_steps=sum(node.type == "unsupported" for node in nodes),
            try_catch_blocks=sum(node.type == "try" for node in nodes),
            retry_configurations=sum(
                error.retry.configured for error in contract.error_handling
            ),
            formula_transformations=transformations.formula,
            conditional_transformations=transformations.conditional,
        )

    def _architecture(
        self,
        contract: SourceContract,
        nodes: list[Node],
    ) -> ArchitectureSummary:
        systems = list(dict.fromkeys(
            dependency.name for dependency in contract.dependencies
        ))
        pattern_parts = [contract.trigger.type.upper() or "Trigger"]
        if any(node.type == "condition" for node in nodes):
            pattern_parts.append("conditional routing")
        if contract.data_flows:
            pattern_parts.append("data transformation")
        if any(
            node.provider == "rest" or "rest" in (node.provider or "").casefold()
            for node in nodes
        ):
            pattern_parts.append("REST call")
        if any(
            "async" in (node.operation or "").casefold()
            or "async" in (node.source_operation or "").casefold()
            for node in nodes
        ):
            pattern_parts.append("asynchronous recipe call")
        if contract.error_handling:
            pattern_parts.append("Try/Catch handling")
        description = (
            " → ".join(pattern_parts)
            if pattern_parts
            else "Architecture not available from source"
        )
        return ArchitectureSummary(
            description=description,
            systems=systems,
            pattern=" → ".join(pattern_parts),
            source_node_ids=[node.id for node in nodes],
        )

    @staticmethod
    def _at_a_glance(
        contract: SourceContract,
        scenarios: list[Scenario],
        quality: list[QualityArea],
    ) -> dict[str, str]:
        entries = {
            "Purpose": (
                (
                    redact_source_text(contract.integration.description.strip())
                    or "Not available from source"
                )
                if contract.integration.description
                else "Not available from source"
            ),
            "Trigger": (
                f"{contract.trigger.type} — {contract.trigger.operation}"
                if contract.trigger.type or contract.trigger.operation
                else "Not available from source"
            ),
        }
        if scenarios:
            entries["Supported scenarios"] = str(len(scenarios))
        if contract.dependencies:
            entries["Dependencies"] = str(len(contract.dependencies))
        if contract.responses:
            entries["Response statuses"] = ", ".join(
                str(response.status_code) for response in contract.responses
            )
        retry_count = sum(
            error.retry.configured for error in contract.error_handling
        )
        enabled_retry_count = sum(
            error.retry.enabled for error in contract.error_handling
        )
        if contract.error_handling:
            entries["Retry policy"] = (
                f"{retry_count} configured; {enabled_retry_count} enabled"
                if retry_count
                else "No retry configuration present in parsed Catch blocks"
            )
        confidence_counts = Counter(item.confidence for item in quality)
        if confidence_counts["Low"] > len(quality) // 2:
            entries["Documentation confidence"] = "Low"
        elif confidence_counts["High"] == len(quality):
            entries["Documentation confidence"] = "High"
        else:
            entries["Documentation confidence"] = "Medium"
        if contract.integration.concurrency is not None:
            entries["Concurrency"] = str(contract.integration.concurrency)
        return entries

    def _change_impact(
        self,
        contract: SourceContract,
        scenarios: list[Scenario],
        observed_inputs: list[ObservedInputField],
        rules: list[RuleSummary],
    ) -> list[ChangeImpact]:
        results: list[ChangeImpact] = []
        for observed in observed_inputs:
            scenarios_used = [
                scenario
                for scenario in scenarios
                if observed.path in scenario.condition
            ]
            mappings_used = [
                flow
                for flow in contract.data_flows
                if observed.path in flow.source.path
                or observed.path in (flow.transformation.expression or "")
            ]
            responses_used = [
                response
                for response in contract.responses
                if any(
                    observed.path.rsplit(".", 1)[-1] in field
                    for field in response.body
                )
            ]
            rules_used = [
                rule
                for rule in rules
                if observed.path in rule.condition
            ]
            usage_kinds = sum(
                bool(items)
                for items in (
                    scenarios_used,
                    mappings_used,
                    responses_used,
                    rules_used,
                )
            )
            impact = (
                "High"
                if usage_kinds >= 3 or len(mappings_used) >= 5
                else ("Medium" if usage_kinds >= 2 else "Low")
            )
            results.append(
                ChangeImpact(
                    item=observed.path,
                    used_by_scenarios=len(scenarios_used),
                    used_by_mappings=len(mappings_used),
                    used_by_response_fields=len(responses_used),
                    used_by_rules=len(rules_used),
                    impact=impact,
                    source_node_ids=observed.source_node_ids,
                )
            )
        return results[:40]

    @staticmethod
    def _field_label(path: str) -> str:
        part = path.rsplit(".", 1)[-1]
        part = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", part)
        return part.replace("_", " ").title()
