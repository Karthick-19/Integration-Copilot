from app.models.condition import Condition
from app.models.contract import SourceContract
from app.models.node import Node

from .flow_diagram import FlowDiagramGenerator
from .sections import (
    Documentation,
    IntegrationSummary,
    ProcessingStep,
    TriggerSummary,
)


class DocumentationGenerator:
    """Build deterministic documentation from a canonical source contract."""

    def generate(self, contract: SourceContract) -> Documentation:
        integration = IntegrationSummary(
            name=contract.integration.name,
            description=contract.integration.description,
            version=contract.integration.version,
            status=contract.integration.status,
            concurrency=contract.integration.concurrency,
        )
        trigger = TriggerSummary(
            id=contract.trigger.id,
            type=contract.trigger.type,
            provider=contract.trigger.provider,
            operation=contract.trigger.operation,
            inputs=contract.trigger.inputs,
        )

        title = contract.integration.name.strip() or "Integration Documentation"
        overview = self._build_overview(contract, title)

        return Documentation(
            title=title,
            overview=overview,
            integration=integration,
            trigger=trigger,
            processing_flow=[
                self._build_processing_step(node)
                for node in sorted(
                    contract.nodes,
                    key=lambda item: item.sequence,
                )
            ],
            flow_diagram=FlowDiagramGenerator().generate(contract),
            business_rules=contract.business_rules,
            data_flows=contract.data_flows,
            dependencies=contract.dependencies,
            error_handling=contract.error_handling,
            responses=sorted(
                contract.responses,
                key=lambda response: response.status_code,
            ),
        )

    @staticmethod
    def _build_overview(
        contract: SourceContract,
        title: str,
    ) -> str:
        description = (contract.integration.description or "").strip()
        if description:
            return description

        trigger = contract.trigger
        provider_name = next(
            (
                dependency.name
                for dependency in contract.dependencies
                if dependency.provider == trigger.provider
            ),
            trigger.provider,
        )
        trigger_name = ".".join(
            part for part in (provider_name, trigger.operation) if part
        )
        trigger_summary = (
            f" It is triggered by {trigger.type.upper()}"
            f" ({trigger_name})."
            if trigger_name
            else ""
        )
        return (
            f"{title} is an {contract.integration.status} "
            f"{contract.source.platform.title()} "
            f"{contract.source.source_type}."
            f"{trigger_summary}"
        )

    def _build_processing_step(self, node: Node) -> ProcessingStep:
        condition = self._condition_to_text(node.condition)
        if node.label:
            name = node.label
        elif node.type == "condition":
            name = "Condition"
        elif node.type == "unsupported":
            name = (
                "Unsupported condition structure"
                if condition
                else "Unsupported Workato step"
            )
        elif node.operation:
            name = self._format_operation(node.operation)
        else:
            name = node.type.replace("_", " ").title()

        return ProcessingStep(
            node_id=node.id,
            type=node.type,
            name=name,
            provider=node.provider,
            operation=node.operation,
            condition=condition or None,
            children=[
                self._build_processing_step(child)
                for child in sorted(
                    node.children,
                    key=lambda item: item.sequence,
                )
            ],
        )

    @staticmethod
    def _format_operation(operation: str) -> str:
        return operation.replace("_", " ").capitalize()

    @staticmethod
    def _condition_to_text(condition: Condition | None) -> str:
        return condition.to_expression() if condition else ""
