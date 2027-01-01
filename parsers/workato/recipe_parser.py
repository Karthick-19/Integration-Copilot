import json
import re
from pathlib import Path
from typing import Any, Literal

from app.models.contract import SourceContract
from app.models.source import Source
from app.models.integration import Integration
from app.models.trigger import Trigger, TriggerInput, TriggerOutput
from app.models.node import Node
from app.models.condition import Condition, ConditionRule
from app.models.data_flow import (
    DataFlow,
    DataFlowEndpoint,
    Transformation,
)
from app.models.dependency import Dependency
from app.models.response import Response
from app.models.error_handling import ErrorHandling, RetryConfig
from app.models.business_rule import BusinessRule


class WorkatoRecipeParser:
    _DATAPILL_EXPRESSION = re.compile(
        r"(?:#\{)?_dp\('((?:\\.|[^'\\])*)'\)(?:\})?"
    )

    def parse_file(
        self,
        file_path: str | Path,
    ) -> SourceContract:
        """
        Load a Workato recipe JSON file and parse it
        into the canonical SourceContract.
        """

        path = Path(file_path)

        with path.open("r", encoding="utf-8") as file:
            raw_recipe = json.load(file)

        return self.parse(raw_recipe)

    def parse(
        self,
        raw_recipe: dict[str, Any],
    ) -> SourceContract:
        """
        Parse a raw Workato recipe into the canonical model.
        """

        if not isinstance(raw_recipe, dict):
            raise TypeError("raw_recipe must be a dictionary")

        source = self._parse_source(raw_recipe)
        integration = self._parse_integration(raw_recipe)
        trigger = self._parse_trigger(raw_recipe)

        code = self._as_dict(raw_recipe.get("code"))
        blocks = self._as_blocks(code.get("block"))
        nodes = self._parse_nodes(blocks)

        data_flows = self._parse_data_flows(
            raw_recipe
        )
        data_flows.extend(
            self._parse_mapper_data_flows_from_nodes(nodes)
        )
        data_flows = self._annotate_mapping_branches(nodes, data_flows)
        data_flows = self._deduplicate_data_flows(data_flows)
        dependencies = self._parse_dependencies(nodes)
        responses = self._parse_responses(
            code.get("input")
        )
        error_handling = self._parse_error_handling(blocks)
        business_rules = self._parse_business_rules(blocks)

        return SourceContract(
            contract_version="1.0",
            source=source,
            integration=integration,
            trigger=trigger,
            nodes=nodes,
            data_flows=data_flows,
            dependencies=dependencies,
            responses=responses,
            error_handling=error_handling,
            business_rules=business_rules,
        )

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _as_blocks(value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []

        return [
            block
            for block in value
            if isinstance(block, dict)
        ]

    @staticmethod
    def _to_int(value: Any, default: int = 0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _deduplicate_data_flows(
        flows: list[DataFlow],
    ) -> list[DataFlow]:
        unique_flows: list[DataFlow] = []
        seen: dict[tuple[Any, ...], int] = {}

        for flow in flows:
            key = (
                flow.source.node_id,
                flow.source.path,
                flow.target.node_id,
                flow.target.path,
                flow.transformation.type,
                flow.transformation.expression,
                flow.branch_id,
            )
            existing_index = seen.get(key)
            if existing_index is None:
                seen[key] = len(unique_flows)
                unique_flows.append(flow)
                continue
            existing = unique_flows[existing_index]
            unique_flows[existing_index] = existing.model_copy(
                update={
                    "occurrences": (
                        existing.occurrences + flow.occurrences
                    )
                }
            )

        return unique_flows

    @staticmethod
    def _annotate_mapping_branches(
        nodes: list[Node],
        flows: list[DataFlow],
    ) -> list[DataFlow]:
        branch_by_node: dict[str, str] = {}

        def visit(node: Node, branch_id: str = "common") -> None:
            if node.type == "condition" and node.children:
                for child in node.children:
                    local_branch = f"{node.id}:{child.id}"
                    child_branch_id = (
                        local_branch
                        if branch_id == "common"
                        else f"{branch_id}/{local_branch}"
                    )
                    visit(child, child_branch_id)
                return
            branch_by_node[node.id] = branch_id
            for child in node.children:
                visit(child, branch_id)

        for node in nodes:
            visit(node)

        annotated = []
        for flow in flows:
            branch_ids = {
                branch_by_node[node_id]
                for node_id in (flow.source.node_id, flow.target.node_id)
                if node_id in branch_by_node
                and branch_by_node[node_id] != "common"
            }
            branch_id = (
                next(iter(branch_ids))
                if len(branch_ids) == 1
                else "cross-branch"
                if branch_ids
                else "common"
            )
            annotated.append(
                flow.model_copy(update={"branch_id": branch_id})
            )
        return annotated

    def _flatten_nodes(self, nodes):
        result = []

        for node in nodes:
            result.append(node)
            result.extend(self._flatten_nodes(node.children))

        return result

    def _normalize_dependency_type(
        self,
        provider: str | None,
    ) -> str:
        if not provider:
            return "other"

        provider_type_map = {
            "workato_api_platform": "application",
            "google_sheets": "application",
            "gmail": "application",
            "workato_db_table": "database",
            "lookup_table": "lookup_table",
            "workato_variable": "other",
            "workato_mapper": "other",
            "logger": "other",
        }

        return provider_type_map.get(provider, "application")

    @staticmethod
    def _normalize_dependency_category(
        provider: str | None,
    ) -> Literal["external", "platform"]:
        platform_providers = {
            "workato_api_platform",
            "workato_variable",
            "workato_mapper",
            "lookup_table",
            "logger",
        }
        return "platform" if provider in platform_providers else "external"

    def _normalize_dependency_name(
        self,
        provider: str | None,
    ) -> str:
        if not provider:
            return "Unknown"

        provider_name_map = {
            "workato_api_platform": "Workato API Platform",
            "google_sheets": "Google Sheets",
            "gmail": "Gmail",
            "workato_db_table": "Workato Database",
            "lookup_table": "Lookup Table",
            "workato_variable": "Workato Variables",
            "workato_mapper": "Workato Mapper",
            "logger": "Logger",
        }

        return provider_name_map.get(provider, provider)

    def _parse_dependencies(
        self,
        nodes: list[Node],
    ) -> list[Dependency]:
        dependencies = []
        seen: dict[tuple[str, str, str], int] = {}

        def visit(node: Node) -> None:
            provider = node.provider

            if provider:
                dependency_type = self._normalize_dependency_type(
                    provider
                )
                dependency_name = self._normalize_dependency_name(
                    provider
                )
                key = (
                    dependency_type,
                    dependency_name,
                    provider,
                )

                dependency_index = seen.get(key)
                if dependency_index is None:
                    dependencies.append(
                        Dependency(
                            type=dependency_type,
                            name=dependency_name,
                            category=self._normalize_dependency_category(
                                provider
                            ),
                            provider=provider,
                            reference=None,
                            source_node_ids=[node.id],
                        )
                    )
                    seen[key] = len(dependencies) - 1
                else:
                    dependency = dependencies[dependency_index]
                    if node.id not in dependency.source_node_ids:
                        dependency.source_node_ids.append(node.id)

            for child in node.children:
                visit(child)

        for node in nodes:
            visit(node)

        return dependencies

    def _normalize_response_type(
        self,
        status_code: int,
    ) -> str:
        if 200 <= status_code < 300:
            return "success"

        if 400 <= status_code < 600:
            return "error"

        return "other"

    def _parse_response_schema(
        self,
        schema: Any,
    ) -> dict[str, Any]:
        result = {}
        for field in self._parse_schema(schema):
            name = field.get("name")
            if not isinstance(name, str) or not name:
                continue

            result[name] = {
                "label": field.get("label"),
                "data_type": field.get("type"),
                "required": not field.get("optional", False),
                "allowed_values": self._schema_allowed_values(field),
            }

        return result

    def _parse_response_definitions(
        self,
        trigger_input: dict[str, Any] | None,
    ) -> list[Response]:
        if not isinstance(trigger_input, dict):
            return []

        response_config = trigger_input.get("response", {})
        if not isinstance(response_config, dict):
            return []

        response_definitions = response_config.get(
            "responses",
            [],
        )
        if not isinstance(response_definitions, list):
            return []

        responses = []

        for response_definition in response_definitions:
            if not isinstance(response_definition, dict):
                continue

            try:
                status_code = int(
                    response_definition.get("http_status_code")
                )
            except (TypeError, ValueError):
                continue

            responses.append(
                Response(
                    status_code=status_code,
                    type=self._normalize_response_type(status_code),
                    body=self._parse_response_schema(
                        response_definition.get("body_schema")
                    ),
                    source_node_id=None,
                )
            )

        return responses

    def _parse_responses(
        self,
        trigger_input: dict[str, Any] | None,
    ) -> list[Response]:
        return self._parse_response_definitions(trigger_input)

    def _parse_error_handling(
        self,
        blocks: Any,
    ) -> list[ErrorHandling]:
        error_handling = []

        def visit_blocks(block_list: list[dict[str, Any]]) -> None:
            safe_blocks = self._as_blocks(block_list)
            for index, block in enumerate(safe_blocks):

                if block.get("keyword") == "try":
                    nested_blocks = self._as_blocks(
                        block.get("block")
                    )
                    catch_block = self._find_catch_block(nested_blocks)

                    if catch_block is None:
                        catch_block = self._find_catch_block(
                            safe_blocks[index + 1:]
                        )

                    if catch_block:
                        error_handling.append(
                            self._build_error_handling(
                                try_block_id=block.get("as"),
                                catch_block=catch_block,
                            )
                        )

                nested_blocks = block.get("block")
                if isinstance(nested_blocks, list):
                    visit_blocks(nested_blocks)

        visit_blocks(blocks if isinstance(blocks, list) else [])
        return error_handling

    def _find_catch_block(
        self,
        blocks: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        for block in self._as_blocks(blocks):
            if block.get("keyword") == "catch":
                return block

        return None

    def _build_error_handling(
        self,
        try_block_id: str | None,
        catch_block: dict[str, Any],
    ) -> ErrorHandling:
        retry_config = self._parse_retry_config(catch_block)
        actions = self._parse_error_actions(catch_block)
        strategy = self._determine_error_strategy(
            retry_config=retry_config,
            actions=actions,
        )

        return ErrorHandling(
            scope_node_id=try_block_id or catch_block.get("as", "unknown"),
            strategy=strategy,
            retry=retry_config,
            actions=actions,
            source_node_ids=[
                node_id
                for node_id in (
                    try_block_id,
                    catch_block.get("as"),
                )
                if isinstance(node_id, str) and node_id
            ],
        )

    def _parse_retry_config(
        self,
        catch_block: dict[str, Any],
    ) -> RetryConfig:
        retry_options = self._as_dict(catch_block.get("input"))

        max_retry_count = retry_options.get(
            "max_retry_count",
            catch_block.get("max_retry_count"),
        )
        retry_interval = retry_options.get(
            "retry_interval",
            catch_block.get("retry_interval"),
        )
        retry_interval_unit = retry_options.get(
            "retry_interval_unit",
            retry_options.get(
                "retry_interval_units",
                catch_block.get("retry_interval_unit"),
            ),
        )

        try:
            max_attempts = int(max_retry_count or 0)
        except (TypeError, ValueError):
            max_attempts = 0

        try:
            interval = int(retry_interval or 0)
        except (TypeError, ValueError):
            interval = 0

        return RetryConfig(
            configured=(
                max_retry_count is not None
                or retry_interval is not None
            ),
            enabled=max_attempts > 0,
            max_attempts=max_attempts,
            interval=interval,
            interval_unit=(
                retry_interval_unit
                if isinstance(retry_interval_unit, str)
                else None
            ),
        )

    def _parse_error_actions(
        self,
        catch_block: dict[str, Any],
    ) -> list[str]:
        actions = []
        nested_blocks = catch_block.get("block", [])

        if not isinstance(nested_blocks, list):
            return actions

        for block in nested_blocks:
            if not isinstance(block, dict):
                continue

            keyword = block.get("keyword")
            if keyword == "action":
                operation = self._normalize_operation(
                    block.get("provider"),
                    block.get("name"),
                )
                if operation:
                    actions.append(operation)
            elif keyword == "stop":
                actions.append("stop")

        return actions

    def _determine_error_strategy(
        self,
        retry_config: RetryConfig,
        actions: list[str],
    ) -> str:
        if retry_config.enabled:
            return "retry"

        if "stop" in actions:
            return "stop"

        if "log" in actions:
            return "log"

        return "catch"

    # ------------------------------------------------------------------
    # SOURCE
    # ------------------------------------------------------------------

    def _parse_source(
        self,
        recipe: dict[str, Any],
    ) -> Source:

        code = self._as_dict(recipe.get("code"))

        return Source(
            platform="workato",
            source_type="recipe",
            source_id=(
                code.get("uuid")
                if isinstance(code.get("uuid"), str)
                else ""
            ),
            source_version=self._to_int(recipe.get("version")),
        )

    # ------------------------------------------------------------------
    # INTEGRATION
    # ------------------------------------------------------------------

    def _parse_integration(
        self,
        recipe: dict[str, Any],
    ) -> Integration:

        return Integration(
            name=(
                recipe.get("name")
                if isinstance(recipe.get("name"), str)
                else ""
            ),
            description=(
                recipe.get("description")
                if isinstance(recipe.get("description"), str)
                else None
            ),
            version=self._to_int(recipe.get("version")),
            status=(
                "inactive"
                if recipe.get("disabled")
                else "active"
            ),
            concurrency=(
                self._to_int(recipe.get("concurrency"))
                if recipe.get("concurrency") is not None
                else None
            ),
        )

    # ------------------------------------------------------------------
    # TRIGGER
    # ------------------------------------------------------------------

    def _parse_trigger(
        self,
        recipe: dict[str, Any],
    ) -> Trigger:

        code = self._as_dict(recipe.get("code"))

        trigger_id = code.get("as")
        provider = code.get("provider")
        operation = code.get("name")
        trigger_id = trigger_id if isinstance(trigger_id, str) else ""
        provider = provider if isinstance(provider, str) else ""
        operation = operation if isinstance(operation, str) else ""

        trigger_type = self._get_trigger_type(
            provider
        )

        inputs = self._parse_trigger_inputs(
            code
        )

        outputs = self._parse_trigger_outputs(
            code
        )

        return Trigger(
            id=trigger_id,
            type=trigger_type,
            provider=provider,
            operation=operation,
            inputs=inputs,
            outputs=outputs,
        )

    def _get_trigger_type(
        self,
        provider: str,
    ) -> str:

        if provider == "workato_api_platform":
            return "api"

        return "unknown"

    def _parse_trigger_inputs(
        self,
        code: dict[str, Any],
    ) -> list[TriggerInput]:

        input_config = self._as_dict(code.get("input"))
        request = self._as_dict(input_config.get("request"))

        schema = (
            request.get("schema")
            or request.get("body_schema")
            or request.get("body")
        )

        if not schema:
            return []

        fields = self._parse_schema(schema)

        return [
            TriggerInput(
                name=(
                    field.get("name")
                    if isinstance(field.get("name"), str)
                    else ""
                ),
                label=(
                    field.get("label")
                    if isinstance(field.get("label"), str)
                    else None
                ),
                data_type=(
                    field.get("type")
                    if isinstance(field.get("type"), str)
                    else None
                ),
                required=not field.get(
                    "optional",
                    False,
                ),
                allowed_values=self._schema_allowed_values(field),
            )
            for field in fields
        ]

    def _parse_trigger_outputs(
        self,
        code: dict[str, Any],
    ) -> list[TriggerOutput]:

        input_config = self._as_dict(code.get("input"))
        response_config = self._as_dict(input_config.get("response"))
        responses = self._as_blocks(response_config.get("responses"))

        outputs = []

        for response in responses:

            schema = response.get(
                "body_schema"
            )

            if not schema:
                continue

            fields = self._parse_schema(
                schema
            )

            for field in fields:
                outputs.append(
                    TriggerOutput(
                        name=(
                            field.get("name")
                            if isinstance(field.get("name"), str)
                            else ""
                        ),
                        label=(
                            field.get("label")
                            if isinstance(field.get("label"), str)
                            else None
                        ),
                        data_type=(
                            field.get("type")
                            if isinstance(field.get("type"), str)
                            else None
                        ),
                        required=not field.get(
                            "optional",
                            False,
                        ),
                        allowed_values=self._schema_allowed_values(field),
                    )
                )

        return outputs

    def _parse_schema(
        self,
        schema: Any,
    ) -> list[dict[str, Any]]:

        if not schema:
            return []

        if isinstance(schema, list):
            return self._as_blocks(schema)

        if isinstance(schema, str):
            try:
                schema = json.loads(schema)
            except (json.JSONDecodeError, TypeError):
                return []

        if isinstance(schema, list):
            return self._as_blocks(schema)
        if not isinstance(schema, dict):
            return []
        if isinstance(schema.get("schema"), (list, dict, str)):
            return self._parse_schema(schema["schema"])
        if isinstance(schema.get("body"), (list, dict, str)):
            return self._parse_schema(schema["body"])
        if isinstance(schema.get("properties"), dict):
            return self._flatten_json_schema(schema)
        if isinstance(schema.get("name"), str):
            return [schema]

        return []

    @classmethod
    def _flatten_json_schema(
        cls,
        schema: dict[str, Any],
        prefix: str = "",
        parent_required: bool = True,
    ) -> list[dict[str, Any]]:
        properties = schema.get("properties")
        if not isinstance(properties, dict):
            return []
        required_names = schema.get("required", [])
        required_names = (
            set(required_names)
            if isinstance(required_names, list)
            else set()
        )
        result: list[dict[str, Any]] = []
        for name, definition in properties.items():
            if not isinstance(name, str) or not isinstance(definition, dict):
                continue
            path = f"{prefix}.{name}" if prefix else name
            is_required = parent_required and name in required_names
            data_type = definition.get("type")
            nested_schema = definition
            if data_type == "array":
                items = definition.get("items")
                if isinstance(items, dict):
                    nested_schema = items
                    nested_prefix = f"{path}[]"
                else:
                    nested_prefix = path
            else:
                nested_prefix = path
            if isinstance(data_type, list):
                data_type = " or ".join(
                    item for item in data_type if isinstance(item, str)
                )
            result.append(
                {
                    "name": path,
                    "label": definition.get("title"),
                    "type": data_type
                    or ("object" if "properties" in definition else None),
                    "optional": not is_required,
                    "enum": definition.get("enum", []),
                }
            )
            result.extend(
                cls._flatten_json_schema(
                    nested_schema,
                    prefix=nested_prefix,
                    parent_required=is_required,
                )
            )
        return result

    @staticmethod
    def _schema_allowed_values(field: dict[str, Any]) -> list[str]:
        values = field.get("enum", field.get("allowed_values", []))
        if not isinstance(values, list):
            return []
        return [
            str(value)
            for value in values
            if isinstance(value, (str, int, float, bool))
        ][:50]

    # ------------------------------------------------------------------
    # NODES
    # ------------------------------------------------------------------

    def _parse_nodes(
        self,
        blocks: Any,
    ) -> list[Node]:
        nodes = []

        fallback_sequence = 1
        for block in self._as_blocks(blocks):
            keyword = block.get("keyword")
            if not isinstance(keyword, str):
                if not block:
                    continue
                keyword = "unknown"

            sequence = self._to_int(
                block.get("number"),
                fallback_sequence,
            )
            raw_node_id = block.get("as")
            node_id = (
                raw_node_id
                if isinstance(raw_node_id, str) and raw_node_id
                else f"node-{sequence}"
            )

            node_type = self._get_node_type(keyword)

            provider = block.get("provider")
            provider = provider if isinstance(provider, str) else None

            source_operation = block.get("name")
            source_operation = (
                source_operation
                if isinstance(source_operation, str)
                else None
            )
            if keyword == "stop" and source_operation is None:
                source_operation = keyword

            operation = self._normalize_operation(
                provider,
                source_operation,
            )

            label = block.get("label")
            label = label if isinstance(label, str) else None

            raw_inputs = block.get("input")
            input_schema_labels = self._input_schema_labels(
                block.get("extended_input_schema")
            )
            normalized_inputs = self._normalize_input_keys(
                raw_inputs if isinstance(raw_inputs, dict) else {},
                input_schema_labels,
            )
            inputs = self._normalize_value(
                normalized_inputs
            )
            outputs = {}

            condition = self._parse_condition(block)
            raw_uuid = block.get("uuid")
            node_uuid = raw_uuid if isinstance(raw_uuid, str) else None
            coverage_reason = None
            if node_type == "unsupported":
                coverage_reason = (
                    "Missing or invalid Workato keyword."
                    if keyword == "unknown"
                    else f"Unsupported Workato keyword: {keyword}"
                )
            elif keyword == "if" and condition is None:
                coverage_reason = (
                    "Unsupported condition structure: expected a compound "
                    "condition."
                )

            nested_blocks = self._as_blocks(block.get("block"))
            catch_blocks = []
            if keyword == "try":
                catch_blocks = [
                    nested
                    for nested in nested_blocks
                    if nested.get("keyword") == "catch"
                ]
                nested_blocks = [
                    nested
                    for nested in nested_blocks
                    if nested.get("keyword") != "catch"
                ]

            children = self._parse_nodes(
                nested_blocks
            )

            node = Node(
                id=node_id,
                sequence=sequence,
                type=node_type,
                uuid=node_uuid,
                coverage_reason=coverage_reason,
                provider=provider,
                operation=operation,
                source_operation=source_operation,
                label=label,
                inputs=inputs,
                outputs=outputs,
                condition=condition,
                children=children,
            )

            nodes.append(node)
            nodes.extend(
                self._parse_nodes(catch_blocks)
            )
            fallback_sequence += 1

        return nodes

    def _input_schema_labels(
        self,
        schema: Any,
    ) -> dict[str, str]:
        labels: dict[str, str] = {}

        def visit(value: Any) -> None:
            if isinstance(value, list):
                for item in value:
                    visit(item)
                return

            if not isinstance(value, dict):
                return

            properties = value.get("properties")
            if isinstance(properties, list):
                visit(properties)
                return

            name = value.get("name")
            label = value.get("label")
            is_generated_id = (
                isinstance(name, str)
                and re.fullmatch(
                    r"[0-9a-f]{8}(?:_[0-9a-f]{4}){3}_[0-9a-f]{12}",
                    name,
                    re.IGNORECASE,
                )
            )
            if (
                is_generated_id
                and isinstance(label, str)
                and label
            ):
                labels[name] = label

        visit(schema)
        return labels

    def _normalize_input_keys(
        self,
        value: Any,
        field_labels: dict[str, str],
    ) -> Any:
        if isinstance(value, dict):
            return {
                field_labels.get(key, key) if isinstance(key, str) else key:
                self._normalize_input_keys(item, field_labels)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [
                self._normalize_input_keys(item, field_labels)
                for item in value
            ]
        return value

    @staticmethod
    def _normalize_target_path(
        target_path: str,
        field_labels: dict[str, str],
    ) -> str:
        parts = target_path.split(".")
        mapped = [field_labels.get(part, part) for part in parts]
        if (
            len(parts) > 1
            and parts[0] == "parameters"
        ):
            mapped = mapped[1:]
        return ".".join(mapped)

    def _get_node_type(
        self,
        keyword: str | None,
    ) -> str:
        if not isinstance(keyword, str):
            return "unknown"

        mapping = {
            "action": "action",
            "if": "condition",
            "try": "try",
            "catch": "catch",
            "stop": "stop",
        }

        return mapping.get(
            keyword,
            "unsupported",
        )

    # ------------------------------------------------------------------
    # CONDITIONS
    # ------------------------------------------------------------------

    def _parse_condition(
        self,
        block: dict[str, Any],
    ) -> Condition | None:
        """
        Convert a Workato IF block into
        the canonical Condition model.
        """

        if not isinstance(block, dict):
            return None

        condition_input = self._as_dict(block.get("input"))

        if condition_input.get(
            "type"
        ) != "compound":
            return None

        operator = condition_input.get(
            "operand",
            "and",
        )
        if not isinstance(operator, str):
            operator = "and"

        rules = []

        for condition in self._as_blocks(
            condition_input.get("conditions")
        ):
            left = condition.get("lhs", "")
            condition_operator = condition.get("operand", "")
            if not isinstance(left, str):
                left = ""
            if not isinstance(condition_operator, str):
                condition_operator = ""

            rules.append(
                ConditionRule(
                    left=self._normalize_expression(left),
                    operator=(
                        self._normalize_condition_operator(
                            condition_operator
                        )
                    ),
                    right=(
                        self._normalize_expression(condition["rhs"])
                        if isinstance(condition.get("rhs"), str)
                        else condition.get("rhs")
                    ),
                )
            )

        return Condition(
            operator=operator,
            rules=rules,
        )

    def _parse_business_rules(
        self,
        blocks: Any,
    ) -> list[BusinessRule]:
        rules = []

        def visit_blocks(block_list: list[dict[str, Any]]) -> None:
            for block in self._as_blocks(block_list):

                if block.get("keyword") == "if":
                    rules.extend(
                        self._parse_if_business_rules(block)
                    )

                nested_blocks = block.get("block")
                if isinstance(nested_blocks, list):
                    visit_blocks(nested_blocks)

        visit_blocks(blocks if isinstance(blocks, list) else [])
        return rules

    def _parse_if_business_rules(
        self,
        if_block: dict[str, Any],
    ) -> list[BusinessRule]:
        condition = self._parse_condition(if_block)
        condition_text = self._condition_to_text(condition)
        if not condition_text:
            return []

        branch_blocks = self._as_blocks(if_block.get("block"))

        if_node_id = if_block.get("as") or (
            f"node-{if_block.get('number', 'unknown')}"
        )
        actions = []

        for block in branch_blocks:

            action_text = self._describe_business_action(block)
            if not action_text:
                continue

            actions.append(action_text)

        if not actions:
            return []

        return [
            BusinessRule(
                id=if_node_id,
                condition=condition_text,
                actions=actions,
                source_node_id=if_node_id,
            )
        ]

    def _condition_to_text(
        self,
        condition: Condition | None,
    ) -> str:
        return condition.to_expression() if condition else ""

    def _describe_business_action(
        self,
        block: dict[str, Any],
    ) -> str | None:
        keyword = block.get("keyword")
        if keyword == "stop":
            return "stop"
        if keyword != "action":
            return None

        operation = self._normalize_operation(
            block.get("provider"),
            block.get("name"),
        )
        if not operation:
            return None

        action_map = {
            "return_response": "return response",
            "send_email": "send email",
            "create_record": "create record",
            "lookup_record": "lookup record",
            "search_records": "search records",
            "set_variable": "set variable",
            "transform": "transform data",
            "log": "log message",
        }

        return action_map.get(operation, operation)

    def _normalize_condition_operator(
        self,
        operator: str,
    ) -> str:

        mapping = {
            "equals_to": "equals",
            "not_equals_to": "not_equals",
            "equals": "equals",
            "not_equals": "not_equals",
            "blank": "blank",
            "not_blank": "not_blank",
            "greater_than": "greater_than",
            "less_than": "less_than",
            "greater_than_or_equal_to":
                "greater_than_or_equal",
            "less_than_or_equal_to":
                "less_than_or_equal",
        }

        return mapping.get(
            operator,
            operator,
        )

    # ------------------------------------------------------------------
    # VALUE NORMALIZATION
    # ------------------------------------------------------------------

    def _normalize_value(
        self,
        value: Any,
    ) -> Any:
        """
        Recursively normalize Workato datapills
        while preserving the original structure.
        """

        if isinstance(value, str):
            return self._normalize_expression(value)

        if isinstance(value, list):
            return [
                self._normalize_value(item)
                for item in value
            ]

        if isinstance(value, dict):
            return {
                key: self._normalize_value(item)
                for key, item in value.items()
            }

        return value

    def _normalize_datapill(
        self,
        value: str | None,
    ) -> str:
        """
        Convert a Workato datapill into a
        semantic dotted path.

        Example:

        #{_dp('...request...emp_id...')}

        becomes:

        request.emp_id
        """

        if not value:
            return ""

        return self._normalize_expression(value)

    def _normalize_expression(
        self,
        value: str | None,
    ) -> str:
        if not value:
            return ""

        return self._DATAPILL_EXPRESSION.sub(
            lambda match: self._datapill_path(match.group(1)),
            value,
        )

    @staticmethod
    def _datapill_path(payload: str) -> str:
        try:
            datapill = json.loads(payload)
        except json.JSONDecodeError:
            # Support the simple `_dp('payload')` form used by legacy exports.
            if payload and not payload.startswith("{"):
                return payload
            return "unresolved value"

        if not isinstance(datapill, dict):
            return "unresolved value"

        path = datapill.get("path", [])
        if not isinstance(path, list):
            return "unresolved value"

        return WorkatoRecipeParser._format_datapill_path(path)

    @staticmethod
    def _format_datapill_path(path: Any) -> str:
        if not isinstance(path, list):
            return "unresolved value"

        normalized_path = []
        for item in path:
            if isinstance(item, str):
                normalized_path.append(item)
            elif isinstance(item, dict):
                path_element_type = item.get("path_element_type")
                if isinstance(path_element_type, str):
                    normalized_path.append(path_element_type)
                else:
                    name = item.get("name")
                    if isinstance(name, str):
                        normalized_path.append(name)

        return ".".join(normalized_path) or "unresolved value"

    # ------------------------------------------------------------------
    # DATAPILL EXTRACTION
    # ------------------------------------------------------------------

    def _extract_datapill_references(
        self,
        value: Any,
    ) -> list[str]:
        """
        Extract normalized datapill references.

        NOTE:
        This method is useful for inspection/testing,
        but provenance-sensitive logic should use
        _extract_raw_datapill_references().
        """

        references = []

        if isinstance(value, str):
            normalized = self._normalize_value(
                value
            )
            return re.findall(
                r"(?<![\w.])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+",
                normalized,
            )

        if isinstance(value, list):

            for item in value:
                references.extend(
                    self._extract_datapill_references(
                        item
                    )
                )

            return references

        if isinstance(value, dict):

            for item in value.values():
                references.extend(
                    self._extract_datapill_references(
                        item
                    )
                )

        return references

    def _extract_raw_datapill_references(
        self,
        value: Any,
    ) -> list[dict[str, str]]:
        """
        Extract datapill provenance BEFORE
        normalization.
        """

        references = []

        if isinstance(value, str):
            for match in self._DATAPILL_EXPRESSION.finditer(value):
                try:
                    datapill = json.loads(match.group(1))
                except json.JSONDecodeError:
                    continue
                if not isinstance(datapill, dict):
                    continue

                references.append(
                    {
                        "provider": datapill.get("provider", ""),
                        "line": datapill.get("line", ""),
                        "path": self._format_datapill_path(
                            datapill.get("path", [])
                        ),
                    }
                )
            return references

        if isinstance(value, list):

            for item in value:

                references.extend(
                    self._extract_raw_datapill_references(
                        item
                    )
                )

            return references

        if isinstance(value, dict):

            for item in value.values():

                references.extend(
                    self._extract_raw_datapill_references(
                        item
                    )
                )

        return references

    def _extract_datapill_usages(
        self,
        value: Any,
        target_path: str = "",
    ) -> list[dict[str, str]]:
        """
        Extract raw datapill references and
        retain where they were used in the
        target node's input.
        """

        usages = []

        if isinstance(value, str):
            for reference in self._extract_raw_datapill_references(value):
                usages.append(
                    {
                        "provider": reference["provider"],
                        "line": reference["line"],
                        "source_path": reference["path"],
                        "target_path": target_path,
                        "expression": value,
                    }
                )
            return usages

        if isinstance(value, dict):

            for key, item in value.items():

                child_path = (
                    f"{target_path}.{key}"
                    if target_path
                    else key
                )

                usages.extend(
                    self._extract_datapill_usages(
                        item,
                        child_path,
                    )
                )

            return usages

        if isinstance(value, list):

            for index, item in enumerate(
                value
            ):

                child_path = (
                    f"{target_path}[{index}]"
                    if target_path
                    else f"[{index}]"
                )

                usages.extend(
                    self._extract_datapill_usages(
                        item,
                        child_path,
                    )
                )

        return usages

    def _get_node_input_references(
        self,
        block: dict[str, Any],
    ) -> list[str]:
        """
        Return all normalized datapill references
        used by a Workato block.
        """

        return self._extract_datapill_references(
            block.get(
                "input",
                {},
            )
        )

    # ------------------------------------------------------------------
    # DATAPILL RESOLUTION
    # ------------------------------------------------------------------

    def _resolve_datapill_reference(
        self,
        value: str,
        trigger_id: str,
        blocks: list[dict[str, Any]],
    ) -> dict[str, str] | None:
        """
        Resolve a semantic datapill path back
        to its producing node.
        """

        if not value:
            return None

        # Trigger output
        if value.startswith(
            "request."
        ):
            return {
                "node_id": trigger_id,
                "path": value,
            }

        for block in blocks:

            result = (
                self._resolve_from_block(
                    value,
                    block,
                )
            )

            if result:
                return result

        return None

    def _resolve_from_block(
        self,
        value: str,
        block: dict[str, Any],
    ) -> dict[str, str] | None:
        """
        Recursively search Workato blocks
        for the node that produces a datapill.
        """

        if not isinstance(block, dict):
            return None

        raw_references = (
            self._extract_raw_datapill_references(
                self._as_dict(block.get("input"))
            )
        )

        for reference in raw_references:

            if (
                reference["path"] == value
                and reference["line"]
            ):

                return {
                    "node_id": reference["line"],
                    "path": value,
                }

        for child in self._as_blocks(block.get("block")):

            result = (
                self._resolve_from_block(
                    value,
                    child,
                )
            )

            if result:
                return result

        return None

    # ------------------------------------------------------------------
    # DATA FLOWS
    # ------------------------------------------------------------------

    def _parse_data_flows(
        self,
        recipe: Any,
    ) -> list[DataFlow]:
        """
        Build canonical DataFlow objects
        from raw Workato datapill usage.
        """

        if not isinstance(recipe, dict):
            return []

        flows = []
        code = self._as_dict(recipe.get("code"))

        trigger_id = code.get(
            "as",
            ""
        )

        blocks = code.get(
            "block",
            [],
        )

        blocks = self._as_blocks(blocks)
        trigger_id = trigger_id if isinstance(trigger_id, str) else ""

        for block in blocks:

            flows.extend(
                self._parse_block_data_flows(
                    block,
                    trigger_id,
                    blocks,
                )
            )

        return flows

    def _parse_block_data_flows(
        self,
        block: dict[str, Any],
        trigger_id: str,
        all_blocks: list[dict[str, Any]],
    ) -> list[DataFlow]:

        if not isinstance(block, dict):
            return []

        flows = []

        node_id = block.get("as")
        if not isinstance(node_id, str) or not node_id:
            raw_sequence = block.get("number")
            try:
                node_id = f"node-{int(raw_sequence)}"
            except (TypeError, ValueError):
                node_id = None

        keyword = block.get(
            "keyword"
        )

        # Conditions are business logic rather
        # than direct field mappings.
        #
        # We will model their references later
        # as business rules / logic.
        if (
            node_id
            and keyword == "action"
        ):
            input_schema_labels = self._input_schema_labels(
                block.get("extended_input_schema")
            )

            usages = (
                self._extract_datapill_usages(
                    block.get(
                        "input",
                        {},
                    )
                )
            )

            for usage in usages:

                source = (
                    self._resolve_datapill_reference(
                        usage[
                            "source_path"
                        ],
                        trigger_id,
                        all_blocks,
                    )
                )

                if not source:
                    continue

                flows.append(
                    DataFlow(
                        source=DataFlowEndpoint(
                            node_id=source[
                                "node_id"
                            ],
                            path=source[
                                "path"
                            ],
                        ),
                        target=DataFlowEndpoint(
                            node_id=node_id,
                            path=self._normalize_target_path(
                                usage["target_path"],
                                input_schema_labels,
                            ),
                        ),
                        transformation=Transformation(
                            type=self._normalize_transformation_type(
                                usage["expression"]
                            ),
                            expression=self._normalize_transformation_expression(
                                usage["expression"]
                            ),
                        ),
                    )
                )

        for child in self._as_blocks(block.get("block")):

            flows.extend(
                self._parse_block_data_flows(
                    child,
                    trigger_id,
                    all_blocks,
                )
            )

        return flows
    def _normalize_operation(
        self,
        provider: str | None,
        operation: str | None,
    ) -> str | None:
        if not operation:
            return None

        provider_operation_map = {
            "google_sheets": {
                "search_spreadsheet_rows_v4_new": "search_records",
            },
            "gmail": {
                "send_mail": "send_email",
            },
            "workato_db_table": {
                "add_record": "create_record",
            },
            "lookup_table": {
                "get_entry": "lookup_record",
            },
            "workato_variable": {
                "declare_variable": "set_variable",
            },
            "workato_mapper": {
                "map": "transform",
            },
            "logger": {
                "log_message": "log",
            },
            "workato_api_platform": {
                "return_response": "return_response",
            },
        }

        # Provider-independent operations
        if operation == "stop":
            return "stop"

        provider_map = provider_operation_map.get(provider, {})

        return provider_map.get(operation, operation)

    def _normalize_transformation_type(
        self,
        value: Any,
    ) -> str:
        if value is None:
            return "direct"

        if isinstance(value, (int, float, bool)):
            return "constant"

        if isinstance(value, str):
            value = value.strip()
            if not value:
                return "constant"

            if re.fullmatch(r"#\{_dp\('.*'\)\}", value):
                return "direct"

            if self._looks_like_formula(value):
                return "formula"

            if self._is_datapill(value):
                return "formula"

            return "constant"

        if isinstance(value, dict):
            if self._contains_formula(value):
                return "formula"
            if self._contains_datapill(value):
                return "direct"

        return "constant"

    def _is_datapill(
        self,
        value: Any,
    ) -> bool:
        return isinstance(value, str) and (
            "#{" in value or "_dp(" in value
        )

    def _looks_like_formula(
        self,
        value: str,
    ) -> bool:
        if not isinstance(value, str):
            return False

        formula_indicators = (
            "_dp(",
            "#{",
            ".present?",
            ".blank?",
            ".upcase",
            ".downcase",
            ".strip",
            ".to_i",
            ".to_s",
            ".to_f",
            ".split",
            ".join",
            ".gsub",
            ".sub",
            ".length",
            ".map",
            ".select",
            ".where",
        )

        if re.fullmatch(r"\s*#\{_dp\('.*'\)\}\s*", value):
            return False

        return any(
            indicator in value
            for indicator in formula_indicators
        )

    def _contains_formula(
        self,
        value: dict[str, Any],
    ) -> bool:
        for item in value.values():
            if isinstance(item, str) and self._looks_like_formula(item):
                return True
            if isinstance(item, dict) and self._contains_formula(item):
                return True
            if isinstance(item, list) and self._list_contains_formula(item):
                return True

        return False

    def _contains_datapill(
        self,
        value: dict[str, Any],
    ) -> bool:
        for item in value.values():
            if isinstance(item, str) and self._is_datapill(item):
                return True
            if isinstance(item, dict) and self._contains_datapill(item):
                return True
            if isinstance(item, list) and self._list_contains_datapill(item):
                return True

        return False

    def _list_contains_formula(
        self,
        values: list[Any],
    ) -> bool:
        for value in values:
            if isinstance(value, str) and self._looks_like_formula(value):
                return True
            if isinstance(value, dict) and self._contains_formula(value):
                return True
            if isinstance(value, list) and self._list_contains_formula(value):
                return True

        return False

    def _list_contains_datapill(
        self,
        values: list[Any],
    ) -> bool:
        for value in values:
            if isinstance(value, str) and self._is_datapill(value):
                return True
            if isinstance(value, dict) and self._contains_datapill(value):
                return True
            if isinstance(value, list) and self._list_contains_datapill(value):
                return True

        return False

    def _normalize_transformation_expression(
        self,
        value: Any,
    ) -> str | None:
        if value is None:
            return None

        if isinstance(value, str):
            return self._normalize_value(value)

        if isinstance(value, (int, float, bool)):
            return str(value)

        if isinstance(value, (dict, list)):
            return json.dumps(value, sort_keys=True, default=str)

        return None

    def _extract_mapper_mappings(
        self,
        node: Node,
    ) -> list[dict[str, Any]]:
        mappings = node.inputs.get("mappings")
        if isinstance(mappings, list):
            return [
                mapping
                for mapping in mappings
                if isinstance(mapping, dict)
            ]

        if isinstance(mappings, dict):
            if any(
                key in mappings
                for key in ("source", "target", "value")
            ):
                return [mappings]

            return [
                {"target": target, "source": source}
                for target, source in mappings.items()
            ]

        data = node.inputs.get("data")
        if not isinstance(data, dict):
            return []

        mapping_table = data.get("mapping")
        if not isinstance(mapping_table, dict):
            return []

        source_references = self._extract_datapill_references(
            data.get("input", {})
        )
        selector = source_references[0] if source_references else None
        values_by_target: dict[str, dict[str, Any]] = {}

        for case, outputs in mapping_table.items():
            if not isinstance(outputs, dict):
                continue

            for target, output_value in outputs.items():
                values_by_target.setdefault(target, {})[case] = output_value

        return [
            {
                "source": selector,
                "target": target,
                "value": {
                    "selector": selector,
                    "cases": case_values,
                },
            }
            for target, case_values in values_by_target.items()
        ]

    def _parse_mapper_data_flows(
        self,
        node: Node,
    ) -> list[DataFlow]:
        if (
            node.provider != "workato_mapper"
            or node.operation != "transform"
        ):
            return []

        flows = []
        for mapping in self._extract_mapper_mappings(node):
            target = mapping.get("target")
            if target is None or target == "":
                continue

            source = mapping.get("source")
            source_path = self._normalize_transformation_expression(
                source
            ) or f"{node.id}.input"
            expression_value = mapping.get("value")
            if expression_value is None:
                expression_value = source

            flows.append(
                DataFlow(
                    source=DataFlowEndpoint(
                        node_id=node.id,
                        path=source_path,
                    ),
                    target=DataFlowEndpoint(
                        node_id=node.id,
                        path=str(target),
                    ),
                    transformation=Transformation(
                        type="mapping",
                        expression=self._normalize_transformation_expression(
                            expression_value
                        ),
                    ),
                )
            )

        return flows

    def _parse_mapper_data_flows_from_nodes(
        self,
        nodes: list[Node],
    ) -> list[DataFlow]:
        flows = []

        def visit(node: Node) -> None:
            flows.extend(self._parse_mapper_data_flows(node))
            for child in node.children:
                visit(child)

        for node in nodes:
            visit(node)

        return flows