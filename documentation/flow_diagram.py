from dataclasses import dataclass

from app.models.contract import SourceContract
from app.models.node import Node

from .sections import Scenario
from .safety import normalize_workato_display_text, redact_source_text


@dataclass(frozen=True)
class _Exit:
    node_id: str
    edge_label: str | None = None


class FlowDiagramGenerator:
    """Generate Mermaid flowcharts directly from a canonical source contract."""

    def generate(self, contract: SourceContract) -> str:
        return _FlowDiagramBuilder(contract).build()

    def generate_architecture(self, contract: SourceContract) -> str:
        lines = ["flowchart LR"]
        lines.append('  caller["Caller"]')
        trigger = (
            f"{contract.trigger.type or 'Trigger'} — "
            f"{contract.trigger.provider or 'provider unavailable'}."
            f"{contract.trigger.operation or 'operation unavailable'}"
        )
        lines.append(
            f'  trigger["{_FlowDiagramBuilder._escape_label(trigger)}"]'
        )
        lines.append('  recipe["Workato recipe"]')
        lines.append("  caller --> trigger --> recipe")

        external = list(
            dict.fromkeys(
                dependency.name
                for dependency in contract.dependencies
                if dependency.category == "external"
            )
        )
        for index, name in enumerate(external[:5], start=1):
            node_id = f"system{index}"
            label = _FlowDiagramBuilder._escape_label(name)
            lines.append(f'  {node_id}["{label}"]')
            lines.append(f"  recipe -. touches .-> {node_id}")
        if len(external) > 5:
            lines.append(
                f'  more["{len(external) - 5} additional dependencies"]'
            )
            lines.append("  recipe -. touches .-> more")

        if contract.responses:
            statuses = ", ".join(
                str(response.status_code)
                for response in sorted(
                    contract.responses,
                    key=lambda item: item.status_code,
                )
            )
            lines.append(
                f'  responses["Declared responses: '
                f'{_FlowDiagramBuilder._escape_label(statuses)}"]'
            )
            lines.append("  recipe --> responses")
        else:
            lines.append('  responses["Response contract unavailable"]')
            lines.append("  recipe --> responses")
        return "\n".join(lines)

    def generate_scenarios(self, scenarios: list[Scenario]) -> str:
        lines = ["flowchart LR"]
        lines.extend(
            [
                '  input["Trigger input"]',
                '  route{"Scenario routing"}',
                "  input --> route",
            ]
        )
        if not scenarios:
            lines.append('  generic["No multi-field scenarios detected"]')
            lines.append("  route --> generic")
            return "\n".join(lines)

        common = all(scenario.uses_common_pipeline for scenario in scenarios)
        pipeline_id = "common" if common else None
        if pipeline_id:
            lines.append('  common["Common processing pipeline"]')
        for index, scenario in enumerate(scenarios[:8], start=1):
            scenario_id = f"scenario{index}"
            label = _FlowDiagramBuilder._escape_label(scenario.name)
            lines.append(f'  {scenario_id}["{label}"]')
            lines.append(f"  route --> {scenario_id}")
            if pipeline_id:
                lines.append(f"  {scenario_id} --> common")
            elif scenario.processing_path:
                next_step_id = f"step{index}"
                next_step = _FlowDiagramBuilder._escape_label(
                    scenario.processing_path[0]
                )
                lines.append(
                    f'  {next_step_id}["{next_step}"]'
                )
                lines.append(f"  {scenario_id} --> {next_step_id}")
        if len(scenarios) > 8:
            lines.append(
                f'  additional["{len(scenarios) - 8} more scenarios"]'
            )
            lines.append("  route --> additional")
        return "\n".join(lines)


class _FlowDiagramBuilder:
    def __init__(self, contract: SourceContract) -> None:
        self._contract = contract
        self._lines = ["flowchart TD"]
        self._next_node = 0
        self._provider_names = {
            dependency.provider: dependency.name
            for dependency in contract.dependencies
            if dependency.provider
        }
        self._responses = {
            response.status_code: response
            for response in contract.responses
        }

    def build(self) -> str:
        trigger_id = self._add_node(self._trigger_label(), "terminator")
        exits = self._build_sequence(
            sorted(self._contract.nodes, key=lambda node: node.sequence),
            [_Exit(trigger_id)],
        )
        if exits:
            end_id = self._add_node("End of documented steps", "terminator")
            self._connect(exits, end_id)
        return "\n".join(self._lines)

    def _build_sequence(
        self,
        nodes: list[Node],
        incoming: list[_Exit],
    ) -> list[_Exit]:
        current = incoming
        index = 0

        while index < len(nodes):
            node = nodes[index]

            if node.type == "condition":
                decision_id = self._add_node(
                    node.condition.to_expression()
                    if node.condition
                    else "Condition",
                    "decision",
                )
                self._connect(current, decision_id)
                children = sorted(
                    node.children,
                    key=lambda child: child.sequence,
                )
                yes_exits = self._build_sequence(
                    children,
                    [_Exit(decision_id, "Yes")],
                )
                if not children:
                    yes_exits = [_Exit(decision_id, "Yes")]
                current = [*yes_exits, _Exit(decision_id, "No")]
                index += 1
                continue

            if node.type == "try":
                try_id = self._add_node("Try", "subroutine")
                self._connect(current, try_id)
                children = sorted(
                    node.children,
                    key=lambda child: child.sequence,
                )
                exits = self._build_sequence(children, [_Exit(try_id)])
                if not children:
                    exits = [_Exit(try_id)]

                catch_index = index + 1
                while (
                    catch_index < len(nodes)
                    and nodes[catch_index].type == "catch"
                ):
                    catch_node = nodes[catch_index]
                    catch_id = self._add_node("Catch", "subroutine")
                    self._connect([_Exit(try_id, "Error")], catch_id)
                    catch_children = sorted(
                        catch_node.children,
                        key=lambda child: child.sequence,
                    )
                    catch_exits = self._build_sequence(
                        catch_children,
                        [_Exit(catch_id)],
                    )
                    if not catch_children:
                        catch_exits = [_Exit(catch_id)]
                    exits.extend(catch_exits)
                    catch_index += 1

                current = exits
                index = catch_index
                continue

            if node.type == "catch":
                catch_id = self._add_node("Catch", "subroutine")
                self._connect(current, catch_id)
                children = sorted(
                    node.children,
                    key=lambda child: child.sequence,
                )
                current = self._build_sequence(children, [_Exit(catch_id)])
                if not children:
                    current = [_Exit(catch_id)]
                index += 1
                continue

            node_id = self._add_node(
                self._node_label(node),
                "terminator" if self._is_terminal(node) else "operation",
            )
            self._connect(current, node_id)

            if self._is_terminal(node):
                current = []
            elif node.children:
                children = sorted(
                    node.children,
                    key=lambda child: child.sequence,
                )
                current = self._build_sequence(children, [_Exit(node_id)])
            else:
                current = [_Exit(node_id)]
            index += 1

        return current

    def _node_label(self, node: Node) -> str:
        if node.operation == "return_response":
            status_code = self._response_status_code(node)
            if status_code is not None:
                response = self._responses.get(status_code)
                if response is not None:
                    response_type = response.type.replace("_", " ").title()
                    return f"{status_code} {response_type} response"
                return f"HTTP {status_code} response"
            return "Return response"

        if node.type == "stop" or node.operation == "stop":
            return "Stop execution"
        if node.type in {"unsupported", "unknown"}:
            return "Unsupported Workato step"

        name = node.label or node.operation or node.type or "Workato step"
        name = name.replace("_", " ").capitalize()
        if node.provider:
            provider = self._provider_names.get(node.provider, node.provider)
            return f"{provider} — {name}"
        return name

    def _trigger_label(self) -> str:
        trigger_type = self._contract.trigger.type.strip()
        operation = self._contract.trigger.operation.strip()
        if trigger_type.lower() == "api":
            return "API Request"
        if trigger_type and operation:
            return (
                f"{trigger_type.replace('_', ' ').title()} — "
                f"{operation.replace('_', ' ').title()}"
            )
        if trigger_type:
            return f"{trigger_type.replace('_', ' ').title()} Trigger"
        return "Trigger"

    @staticmethod
    def _is_terminal(node: Node) -> bool:
        return (
            node.type == "stop"
            or node.operation == "stop"
            or node.operation == "return_response"
        )

    @staticmethod
    def _response_status_code(node: Node) -> int | None:
        value = node.inputs.get("http_status_code")
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().isdecimal():
            return int(value.strip())
        return None

    def _add_node(self, label: str, shape: str) -> str:
        node_id = f"n{self._next_node}"
        self._next_node += 1
        safe_label = self._escape_label(label)

        if shape == "decision":
            definition = f'{node_id}{{"{safe_label}"}}'
        elif shape == "terminator":
            definition = f'{node_id}(["{safe_label}"])'
        elif shape == "subroutine":
            definition = f'{node_id}[["{safe_label}"]]'
        else:
            definition = f'{node_id}["{safe_label}"]'

        self._lines.append(f"  {definition}")
        return node_id

    def _connect(self, exits: list[_Exit], target: str) -> None:
        for exit_node in exits:
            edge = f"  {exit_node.node_id} -->"
            if exit_node.edge_label:
                edge += f"|{self._escape_label(exit_node.edge_label)}|"
            self._lines.append(f"{edge} {target}")

    @staticmethod
    def _escape_label(value: str) -> str:
        value = normalize_workato_display_text(
            redact_source_text(value) or ""
        )
        normalized = " ".join(value.split())
        return (
            normalized.replace("&", "&amp;")
            .replace("#", "#35;")
            .replace('"', "#quot;")
            .replace("<", "#lt;")
            .replace(">", "#gt;")
            .replace("|", "#124;")
            .replace("`", "#96;")
        )
