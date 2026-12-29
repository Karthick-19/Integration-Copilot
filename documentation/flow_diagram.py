from dataclasses import dataclass

from app.models.contract import SourceContract
from app.models.node import Node


@dataclass(frozen=True)
class _Exit:
    node_id: str
    edge_label: str | None = None


class FlowDiagramGenerator:
    """Generate Mermaid flowcharts directly from a canonical source contract."""

    def generate(self, contract: SourceContract) -> str:
        return _FlowDiagramBuilder(contract).build()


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
