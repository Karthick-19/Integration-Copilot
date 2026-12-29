import json
from pathlib import Path

from app.models.node import Node
from documentation import DocumentationGenerator, MarkdownRenderer
from parsers.workato.recipe_parser import WorkatoRecipeParser


RECIPE_PATH = Path(__file__).parents[1] / "it_support.recipe.json"


def build_documentation():
    contract = WorkatoRecipeParser().parse_file(RECIPE_PATH)
    return DocumentationGenerator().generate(contract)


def test_generator_builds_structured_documentation():
    documentation = build_documentation()

    assert documentation.title == "IT support"
    assert documentation.integration.status == "active"
    assert documentation.trigger.type == "api"
    assert len(documentation.processing_flow) == 3
    assert documentation.flow_diagram.startswith("flowchart TD")


def test_flow_diagram_follows_condition_branches_and_response_statuses():
    diagram = build_documentation().flow_diagram

    assert '["API Request"]' in diagram
    assert '{"request.priority = High"}' in diagram
    assert "-->|Yes|" in diagram
    assert "-->|No|" in diagram
    assert "-->|Error|" in diagram
    assert "400 Error response" in diagram
    assert "200 Success response" in diagram
    assert "Google Sheets — Search records" in diagram
    assert "Stop execution" in diagram
    assert "node-" not in diagram


def test_flow_diagram_escapes_untrusted_node_text():
    contract = WorkatoRecipeParser().parse({})
    contract.nodes = [
        Node(
            id="test-node",
            sequence=1,
            type="action",
            label='Show "quoted" #text <script> | `code`',
        )
    ]

    diagram = DocumentationGenerator().generate(contract).flow_diagram

    assert "#quot;" in diagram
    assert "#35;text" in diagram
    assert "#lt;script#gt;" in diagram
    assert "#124;" in diagram
    assert "#96;code#96;" in diagram
    assert "<script>" not in diagram


def test_overview_uses_source_description_when_present():
    contract = WorkatoRecipeParser().parse_file(RECIPE_PATH)
    contract.integration.description = "Handles IT support requests."

    documentation = DocumentationGenerator().generate(contract)

    assert documentation.overview == "Handles IT support requests."


def test_overview_without_description_uses_contract_metadata():
    documentation = build_documentation()

    assert "active Workato recipe" in documentation.overview
    assert "API (Workato API Platform.receive_request)" in documentation.overview


def test_trigger_inputs_are_preserved():
    documentation = build_documentation()

    assert [field.name for field in documentation.trigger.inputs] == [
        "emp_id",
        "issue_type",
        "issue_description",
        "priority",
        "requested_by",
    ]


def test_processing_flow_preserves_nested_steps_and_conditions():
    documentation = build_documentation()
    try_step = documentation.processing_flow[1]

    assert try_step.type == "try"
    assert any(
        child.type == "condition"
        and child.condition
        and "request.priority = High" in child.condition
        for child in try_step.children
    )
    assert any(
        child.operation == "send_email"
        for condition in try_step.children
        for child in condition.children
    )
    assert documentation.processing_flow[2].type == "catch"


def test_business_rules_are_copied_from_contract():
    documentation = build_documentation()

    assert any(
        rule.condition == "request.priority = High"
        and "send email" in rule.actions
        for rule in documentation.business_rules
    )


def test_dependencies_and_data_flows_are_included():
    contract = WorkatoRecipeParser().parse_file(RECIPE_PATH)
    documentation = build_documentation()

    assert "Gmail" in [dependency.name for dependency in documentation.dependencies]
    assert documentation.data_flows
    assert documentation.data_flows == contract.data_flows


def test_error_handling_and_responses_are_included():
    documentation = build_documentation()

    assert documentation.error_handling[0].actions == ["log", "stop"]
    assert [response.status_code for response in documentation.responses] == [
        200,
        400,
    ]


def test_documentation_supports_json_serialization():
    documentation = build_documentation()

    data = documentation.to_json_dict()
    round_tripped = json.loads(documentation.model_dump_json())

    assert data == round_tripped
    assert data["title"] == "IT support"
    assert len(data["responses"]) == 2
    assert data["flow_diagram"] == documentation.flow_diagram


def test_markdown_contains_deterministic_contract_sections():
    markdown = MarkdownRenderer().render(build_documentation())

    assert "# IT support" in markdown
    assert "## Processing Flow" in markdown
    assert "## Flow Diagram" in markdown
    assert "```mermaid" in markdown
    assert "flowchart TD" in markdown
    assert "- **Type:** API" in markdown
    assert "Workato API Platform — Return response" in markdown
    assert "request.priority = High" in markdown
    assert "## Dependencies" in markdown
    assert "## Error Handling" in markdown
    assert "## Responses" in markdown
    assert "### 200 — Success" in markdown
    assert "### 400 — Error" in markdown


def test_markdown_humanizes_rule_actions_flow_and_error_scope():
    contract = WorkatoRecipeParser().parse_file(RECIPE_PATH)
    markdown = MarkdownRenderer().render(
        DocumentationGenerator().generate(contract)
    )

    assert "### Rule 3" in markdown
    assert "- **Actions:**" in markdown
    assert "  - Send email" in markdown
    assert "Google Sheets — Search records" in markdown
    assert "Workato Database — Create record" in markdown
    assert "parameters.63741592_d513_4cc8_88fb_b45db8ff0514" not in markdown
    assert "`ticket_id`" in markdown
    assert "TRY / CATCH block" in markdown
    assert "bd3604bf" not in markdown
    assert "26c8927c" not in markdown
    assert "a2f0c775" not in markdown


def test_markdown_groups_data_flows_by_target_operation():
    markdown = MarkdownRenderer().render(build_documentation())

    assert (
        "### API request → Google Sheets — Search records"
        in markdown
    )
    assert "| Source field | Target field | Transformation |" in markdown
    assert (
        "| `API request` · `request.emp_id` | `data.col_emp_id` | Direct |"
        in markdown
    )
    assert (
        "### Lookup Table — Lookup record + API request → "
        "Gmail — Send email"
    ) in markdown
    assert "| `body` | Formula:" in markdown


def test_markdown_escapes_pipe_characters_in_data_flow_table_cells():
    contract = WorkatoRecipeParser().parse_file(RECIPE_PATH)
    contract.data_flows[0].source.path = "request.emp_id|legacy"
    markdown = MarkdownRenderer().render(
        DocumentationGenerator().generate(contract)
    )

    assert "`request.emp_id\\|legacy`" in markdown


def test_markdown_uses_explicit_empty_section_fallbacks():
    contract = WorkatoRecipeParser().parse({})
    markdown = MarkdownRenderer().render(
        DocumentationGenerator().generate(contract)
    )

    assert "Not specified in source contract." in markdown
