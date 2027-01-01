import json
from pathlib import Path

from app.models.data_flow import DataFlow, DataFlowEndpoint, Transformation
from app.models.node import Node
from documentation import DocumentationGenerator, MarkdownRenderer
from parsers.workato.recipe_parser import (
    WorkatoRecipeParser,
)


RECIPE_PATH = Path(
    "it_support.recipe.json"
)


def test_parse_it_support_recipe():

    parser = WorkatoRecipeParser()

    contract = parser.parse_file(
        RECIPE_PATH
    )

    assert contract.contract_version == "1.0"

    # Source
    assert (
        contract.source.platform
        == "workato"
    )

    assert (
        contract.source.source_type
        == "recipe"
    )


def test_canonical_contract_normalizes_workato_datapills():
    contract = WorkatoRecipeParser().parse_file(RECIPE_PATH)
    serialized = contract.model_dump_json()

    assert "_dp(" not in serialized
    assert any(
        flow.source.path.startswith("rows.current_item.")
        for flow in contract.data_flows
    )
    create_record = next(
        node
        for node in WorkatoRecipeParser()._flatten_nodes(contract.nodes)
        if node.operation == "create_record"
    )
    assert set(create_record.inputs["parameters"]) >= {
        "ticket_id",
        "emp_id",
        "employee_name",
    }
    assert "parameters.63741592_d513_4cc8_88fb_b45db8ff0514" not in {
        flow.target.path for flow in contract.data_flows
    }
    assert all(
        not flow.target.path.startswith("parameters.")
        for flow in contract.data_flows
    )

    assert (
        contract.source.source_version
        == 9
    )

    # Integration
    assert (
        contract.integration.name
        == "IT support"
    )

    assert (
        contract.integration.version
        == 9
    )

    assert (
        contract.integration.concurrency
        == 1
    )

    # Trigger
    assert (
        contract.trigger.type
        == "api"
    )

    assert (
        contract.trigger.provider
        == "workato_api_platform"
    )

    assert (
        contract.trigger.operation
        == "receive_request"
    )

    input_names = [
        field.name
        for field
        in contract.trigger.inputs
    ]

    assert input_names == [
        "emp_id",
        "issue_type",
        "issue_description",
        "priority",
        "requested_by",
    ]


def test_parse_recipe_nodes():

    parser = WorkatoRecipeParser()

    contract = parser.parse_file(
        RECIPE_PATH
    )

    assert len(
        contract.nodes
    ) == 3

    # --------------------------------------------------
    # First top-level IF
    # --------------------------------------------------

    first_node = contract.nodes[0]

    assert (
        first_node.sequence
        == 1
    )

    assert (
        first_node.type
        == "condition"
    )

    assert (
        first_node.children[0].type
        == "action"
    )

    assert (
        first_node.children[0].provider
        == "workato_api_platform"
    )

    assert (
        first_node.children[0].operation
        == "return_response"
    )

    # --------------------------------------------------
    # TRY block
    # --------------------------------------------------

    try_node = contract.nodes[1]

    assert (
        try_node.sequence
        == 3
    )

    assert (
        try_node.type
        == "try"
    )

    assert len(
        try_node.children
    ) == 8

    # Google Sheets
    assert (
        try_node.children[0].provider
        == "google_sheets"
    )

    assert (
        try_node.children[0].source_operation
        == "search_spreadsheet_rows_v4_new"
    )

    # Nested IF
    nested_if = (
        try_node.children[1]
    )

    assert (
        nested_if.type
        == "condition"
    )

    assert (
        nested_if.children[0].provider
        == "workato_api_platform"
    )

    # Mapper
    mapper = (
        try_node.children[3]
    )

    assert (
        mapper.provider
        == "workato_mapper"
    )

    assert (
        mapper.source_operation
        == "map"
    )

    # Gmail
    priority_if = (
        try_node.children[5]
    )

    assert (
        priority_if.type
        == "condition"
    )

    assert (
        priority_if.children[0].provider
        == "gmail"
    )

    assert (
        priority_if.children[0].source_operation
        == "send_mail"
    )

    # --------------------------------------------------
    # Catch
    # --------------------------------------------------

    catch_node = contract.nodes[2]

    assert (
        catch_node.sequence
        == 14
    )

    assert (
        catch_node.type
        == "catch"
    )

    assert (
        catch_node.children[0].provider
        == "logger"
    )

    assert (
        catch_node.children[0].source_operation
        == "log_message"
    )

    assert (
        catch_node.children[1].type
        == "stop"
    )


def test_parse_recipe_conditions():

    parser = WorkatoRecipeParser()

    contract = parser.parse_file(
        RECIPE_PATH
    )

    # --------------------------------------------------
    # Mandatory field validation
    # --------------------------------------------------

    validation_if = (
        contract.nodes[0]
    )

    assert (
        validation_if.condition
        is not None
    )

    assert (
        validation_if.condition.operator
        == "or"
    )

    assert len(
        validation_if.condition.rules
    ) == 5

    first_rule = (
        validation_if
        .condition
        .rules[0]
    )

    assert (
        first_rule.left
        == "request.emp_id"
    )

    assert (
        first_rule.operator
        == "blank"
    )

    assert (
        first_rule.right
        == ""
    )

    # --------------------------------------------------
    # Employee validation
    # --------------------------------------------------

    employee_if = (
        contract
        .nodes[1]
        .children[1]
    )

    assert (
        employee_if.condition
        is not None
    )

    assert (
        employee_if.condition.operator
        == "or"
    )

    assert (
        employee_if
        .condition
        .rules[0]
        .left
        == "rows.current_item.col_emp_id"
    )

    assert (
        employee_if
        .condition
        .rules[0]
        .operator
        == "blank"
    )

    assert (
        employee_if
        .condition
        .rules[1]
        .left
        == "rows.current_item.col_status"
    )

    assert (
        employee_if
        .condition
        .rules[1]
        .operator
        == "equals"
    )

    assert (
        employee_if
        .condition
        .rules[1]
        .right
        == "Inactive"
    )

    # --------------------------------------------------
    # Priority validation
    # --------------------------------------------------

    priority_if = (
        contract
        .nodes[1]
        .children[5]
    )

    assert (
        priority_if.condition
        is not None
    )

    assert (
        priority_if.condition.operator
        == "and"
    )

    assert (
        priority_if
        .condition
        .rules[0]
        .left
        == "request.priority"
    )

    assert (
        priority_if
        .condition
        .rules[0]
        .operator
        == "equals"
    )

    assert (
        priority_if
        .condition
        .rules[0]
        .right
        == "High"
    )


def test_normalize_action_inputs():

    parser = WorkatoRecipeParser()

    contract = parser.parse_file(
        RECIPE_PATH
    )

    priority_if = (
        contract
        .nodes[1]
        .children[5]
    )

    gmail_node = (
        priority_if.children[0]
    )

    assert (
        gmail_node.source_operation
        == "send_mail"
    )

    assert (
        gmail_node.inputs["to"]
        == "entry.col4"
    )

    assert (
        gmail_node.inputs["subject"]
        == "request.issue_description"
    )

    assert (
        "request.issue_type"
        in gmail_node.inputs["body"]
    )

    assert (
        "request.emp_id"
        in gmail_node.inputs["body"]
    )


def test_extract_datapill_references():

    parser = WorkatoRecipeParser()

    contract = parser.parse_file(
        RECIPE_PATH
    )

    priority_if = (
        contract
        .nodes[1]
        .children[5]
    )

    gmail_node = (
        priority_if.children[0]
    )

    references = (
        parser
        ._extract_datapill_references(
            gmail_node.inputs
        )
    )

    assert (
        "entry.col4"
        in references
    )

    assert (
        "request.issue_description"
        in references
    )

    assert (
        "request.issue_type"
        in references
    )

    assert (
        "request.emp_id"
        in references
    )


def test_resolve_datapill_reference():

    parser = WorkatoRecipeParser()

    contract = parser.parse_file(
        RECIPE_PATH
    )

    with RECIPE_PATH.open(
        encoding="utf-8"
    ) as file:
        recipe = json.load(file)

    blocks = (
        recipe["code"]["block"]
    )

    trigger_id = (
        recipe["code"]["as"]
    )

    # Trigger reference
    result = (
        parser
        ._resolve_datapill_reference(
            "request.issue_type",
            trigger_id,
            blocks,
        )
    )

    assert result is not None

    assert (
        result["node_id"]
        == trigger_id
    )

    assert (
        result["path"]
        == "request.issue_type"
    )

    # Lookup table reference
    result = (
        parser
        ._resolve_datapill_reference(
            "entry.col4",
            trigger_id,
            blocks,
        )
    )

    assert result is not None

    assert (
        result["node_id"]
        == "2aae0b41"
    )

    assert (
        result["path"]
        == "entry.col4"
    )


def test_parse_data_flows():

    parser = WorkatoRecipeParser()

    contract = parser.parse_file(
        RECIPE_PATH
    )

    flows = (
        contract.data_flows
    )

    assert flows

    # --------------------------------------------------
    # Gmail subject
    # --------------------------------------------------

    gmail_subject_flow = next(
        flow
        for flow in flows
        if (
            flow.target.node_id
            == "4e5f368d"
            and
            flow.target.path
            == "subject"
        )
    )

    assert (
        gmail_subject_flow
        .source
        .node_id
        == contract.trigger.id
    )

    assert (
        gmail_subject_flow
        .source
        .path
        == "request.issue_description"
    )

    assert (
        gmail_subject_flow
        .transformation
        .type
        == "direct"
    )

    # --------------------------------------------------
    # Gmail body
    # --------------------------------------------------

    gmail_body_flows = [
        flow
        for flow in flows
        if (
            flow.target.node_id
            == "4e5f368d"
            and
            flow.target.path
            == "body"
        )
    ]

    assert (
        len(gmail_body_flows)
        >= 1
    )

    body_sources = {
        flow.source.path
        for flow
        in gmail_body_flows
    }

    assert (
        "request.issue_type"
        in body_sources
    )

    assert (
        "request.emp_id"
        in body_sources
    )
def test_operation_normalization():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file("it_support.recipe.json")

    nodes = parser._flatten_nodes(contract.nodes)

    assert nodes[1].operation == "return_response"
    assert nodes[1].source_operation == "return_response"

    assert nodes[3].operation == "search_records"
    assert nodes[3].source_operation == "search_spreadsheet_rows_v4_new"

    assert nodes[5].operation == "return_response"
    assert nodes[5].source_operation == "return_response"

    assert nodes[6].operation == "set_variable"
    assert nodes[6].source_operation == "declare_variable"

    assert nodes[7].operation == "transform"
    assert nodes[7].source_operation == "map"

    assert nodes[8].operation == "lookup_record"
    assert nodes[8].source_operation == "get_entry"

    assert nodes[10].operation == "send_email"
    assert nodes[10].source_operation == "send_mail"

    assert nodes[11].operation == "create_record"
    assert nodes[11].source_operation == "add_record"

    assert nodes[12].operation == "return_response"
    assert nodes[12].source_operation == "return_response"

    assert nodes[14].operation == "log"
    assert nodes[14].source_operation == "log_message"

    assert nodes[15].operation == "stop"
    assert nodes[15].source_operation == "stop"
def test_unknown_operation_is_preserved():
    parser = WorkatoRecipeParser()
    assert (
        parser._normalize_operation(
            "some_provider",
            "some_future_operation",
        )
        == "some_future_operation"
    )
def test_missing_operation_is_none():
    parser = WorkatoRecipeParser()
    assert (
        parser._normalize_operation(
            "some_provider",
            None,
        )
        is None
    )


def test_dependencies_include_nested_action_providers():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    providers = {
        dependency.provider
        for dependency in contract.dependencies
    }

    assert providers == {
        "workato_api_platform",
        "google_sheets",
        "workato_variable",
        "workato_mapper",
        "lookup_table",
        "gmail",
        "workato_db_table",
        "logger",
    }


def test_dependency_names_and_types_are_normalized():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)
    dependencies = {
        dependency.provider: dependency
        for dependency in contract.dependencies
    }

    assert dependencies["google_sheets"].name == "Google Sheets"
    assert dependencies["google_sheets"].type == "application"
    assert dependencies["gmail"].name == "Gmail"
    assert dependencies["gmail"].type == "application"
    assert dependencies["workato_db_table"].name == "Workato Database"
    assert dependencies["workato_db_table"].type == "database"
    assert dependencies["lookup_table"].name == "Lookup Table"
    assert dependencies["lookup_table"].type == "lookup_table"


def test_dependencies_distinguish_external_and_platform_components():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)
    dependencies = {
        dependency.provider: dependency
        for dependency in contract.dependencies
    }

    assert dependencies["google_sheets"].category == "external"
    assert dependencies["workato_api_platform"].category == "platform"
    assert dependencies["logger"].category == "platform"


def test_dependencies_are_unique():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)
    dependencies = parser._parse_dependencies(
        contract.nodes + contract.nodes
    )

    keys = [
        (dependency.type, dependency.name, dependency.provider)
        for dependency in dependencies
    ]

    assert len(keys) == len(set(keys))


def test_unknown_dependency_provider_is_preserved():
    parser = WorkatoRecipeParser()

    assert (
        parser._normalize_dependency_type(
            "future_workato_connector"
        )
        == "application"
    )
    assert (
        parser._normalize_dependency_name(
            "future_workato_connector"
        )
        == "future_workato_connector"
    )


def test_response_definitions_include_supported_status_codes():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    status_codes = {
        response.status_code
        for response in contract.responses
    }

    assert {400, 200} <= status_codes


def test_response_types_are_normalized():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)
    responses = {
        response.status_code: response
        for response in contract.responses
    }

    assert responses[400].type == "error"
    assert responses[200].type == "success"


def test_response_schemas_include_defined_fields():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)
    responses = {
        response.status_code: response
        for response in contract.responses
    }

    assert set(responses[400].body) == {"status", "message"}
    assert set(responses[200].body) == {
        "status",
        "ticket_id",
        "assignment_group",
        "message",
    }


def test_mapping_flows_receive_branch_ids():
    condition = Node(
        id="route",
        sequence=1,
        type="condition",
        children=[
            Node(id="invoice-branch", sequence=2, type="action"),
            Node(id="credit-branch", sequence=3, type="action"),
        ],
    )
    flows = [
        DataFlow(
            source=DataFlowEndpoint(node_id="invoice-branch", path="input.kind"),
            target=DataFlowEndpoint(node_id="invoice-branch", path="document.type"),
            transformation=Transformation(type="direct"),
        ),
        DataFlow(
            source=DataFlowEndpoint(node_id="trigger", path="input.shared"),
            target=DataFlowEndpoint(node_id="trigger", path="output.shared"),
            transformation=Transformation(type="direct"),
        ),
    ]

    annotated = WorkatoRecipeParser._annotate_mapping_branches(
        [condition],
        flows,
    )

    assert annotated[0].branch_id == "route:invoice-branch"
    assert annotated[1].branch_id == "common"


def test_request_and_response_json_schemas_preserve_nested_fields_and_enums():
    recipe = {
        "code": {
            "provider": "workato_api_platform",
            "name": "receive_request",
            "input": {
                "request": {
                    "body": {
                        "type": "object",
                        "required": ["documentType", "items"],
                        "properties": {
                            "documentType": {
                                "type": "string",
                                "enum": ["INVOICE", "CREDIT_NOTE"],
                            },
                            "items": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "required": ["amount"],
                                    "properties": {
                                        "amount": {"type": "number"},
                                        "serviceDate": {
                                            "type": "string",
                                            "format": "date",
                                        },
                                    },
                                },
                            },
                        },
                    }
                },
                "response": {
                    "responses": [
                        {
                            "http_status_code": 200,
                            "body_schema": {
                                "type": "object",
                                "required": ["status"],
                                "properties": {
                                    "status": {
                                        "type": "string",
                                        "enum": ["Success", "Error"],
                                    }
                                },
                            },
                        }
                    ]
                },
            },
        }
    }

    contract = WorkatoRecipeParser().parse(recipe)
    inputs = {field.name: field for field in contract.trigger.inputs}
    response = contract.responses[0]

    assert inputs["documentType"].required
    assert inputs["documentType"].allowed_values == [
        "INVOICE",
        "CREDIT_NOTE",
    ]
    assert inputs["items[].amount"].required
    assert not inputs["items[].serviceDate"].required
    assert response.body["status"]["allowed_values"] == ["Success", "Error"]


def test_response_definitions_have_no_source_node():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    assert all(
        response.source_node_id is None
        for response in contract.responses
    )


def test_error_handling_exists():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    assert len(contract.error_handling) == 1


def test_error_handling_strategy():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    assert contract.error_handling[0].strategy == "stop"


def test_error_handling_retry():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)
    retry = contract.error_handling[0].retry

    assert retry.enabled is False
    assert retry.max_attempts == 0
    assert retry.interval == 2


def test_error_handling_actions():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)
    actions = contract.error_handling[0].actions

    assert "log" in actions
    assert "stop" in actions


def test_error_handling_scope():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    assert contract.error_handling[0].scope_node_id == "a2f0c775"


def test_business_rules_exist():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    assert contract.business_rules


def test_business_rules_have_conditions():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    assert all(rule.condition for rule in contract.business_rules)


def test_business_rules_have_actions():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    assert all(rule.actions for rule in contract.business_rules)


def test_business_rules_have_source_node_ids():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    assert all(
        rule.source_node_id
        for rule in contract.business_rules
    )


def test_high_priority_business_rule():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    matching_rules = [
        rule
        for rule in contract.business_rules
        if "High" in rule.condition
    ]

    assert matching_rules
    assert any(
        "send email" in rule.actions
        for rule in matching_rules
    )


def test_datapills_normalize_inside_expressions_and_current_item_paths():
    parser = WorkatoRecipeParser()
    request_pill = "#{_dp('" + json.dumps(
        {
            "pill_type": "output",
            "provider": "workato_api_platform",
            "path": ["request", "from_date"],
        }
    ) + "')}"
    row_pill = "_dp('" + json.dumps(
        {
            "pill_type": "output",
            "provider": "google_sheets",
            "path": [
                "rows",
                {"path_element_type": "current_item"},
                "col_casual_leave",
            ],
        }
    ) + "')"

    normalized = parser._normalize_expression(
        f"from: {request_pill}; balance: {row_pill}"
    )

    assert normalized == (
        "from: request.from_date; "
        "balance: rows.current_item.col_casual_leave"
    )


def test_condition_normalizes_both_sides_and_groups_actions():
    parser = WorkatoRecipeParser()
    left = "#{_dp('" + json.dumps(
        {
            "pill_type": "output",
            "provider": "workato_api_platform",
            "path": ["request", "from_date"],
        }
    ) + "')}"
    right = "#{_dp('" + json.dumps(
        {
            "pill_type": "output",
            "provider": "workato_api_platform",
            "path": ["request", "to_date"],
        }
    ) + "')}"
    contract = parser.parse(
        make_minimal_recipe(
            [
                {
                    "number": 1,
                    "keyword": "if",
                    "input": {
                        "type": "compound",
                        "operand": "and",
                        "conditions": [
                            {
                                "lhs": left,
                                "operand": "greater_than",
                                "rhs": right,
                            }
                        ],
                    },
                    "block": [
                        {
                            "number": 2,
                            "keyword": "action",
                            "provider": "gmail",
                            "name": "send_mail",
                        },
                        {
                            "number": 3,
                            "keyword": "action",
                            "provider": "gmail",
                            "name": "send_mail",
                        },
                        {
                            "number": 4,
                            "keyword": "action",
                            "provider": "workato_db_table",
                            "name": "add_record",
                        },
                    ],
                }
            ]
        )
    )

    assert contract.nodes[0].condition.rules[0].left == "request.from_date"
    assert contract.nodes[0].condition.rules[0].right == "request.to_date"
    assert len(contract.business_rules) == 1
    assert contract.business_rules[0].condition == (
        "request.from_date > request.to_date"
    )
    assert contract.business_rules[0].actions == [
        "send email",
        "send email",
        "create record",
    ]
    markdown = MarkdownRenderer().render(
        DocumentationGenerator().generate(contract)
    )
    assert markdown.count("| R-01 — Send email |") == 1
    assert "send email; send email; create record" in markdown


def test_mapper_data_flows_exist():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    mapper_flows = [
        flow
        for flow in contract.data_flows
        if flow.transformation.type == "mapping"
    ]

    assert mapper_flows


def test_mapper_data_flow_targets_match_recipe_schema():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    targets = {
        flow.target.path
        for flow in contract.data_flows
        if flow.transformation.type == "mapping"
    }

    assert "assignment_group" in targets
    assert "default_priority" in targets


def test_mapper_data_flow_expression_identifies_selector():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    mapper_flows = [
        flow
        for flow in contract.data_flows
        if flow.transformation.type == "mapping"
    ]

    assert any(
        "issue_type" in flow.transformation.expression
        for flow in mapper_flows
        if flow.transformation.expression
    )


def test_data_flow_transformation_types_are_supported():
    parser = WorkatoRecipeParser()
    contract = parser.parse_file(RECIPE_PATH)

    valid_types = {
        "direct",
        "mapping",
        "formula",
        "constant",
    }

    assert all(
        flow.transformation.type in valid_types
        for flow in contract.data_flows
    )


def test_transformation_type_classifies_direct_formula_and_constant():
    parser = WorkatoRecipeParser()

    assert parser._normalize_transformation_type(
        "#{_dp('payload')}"
    ) == "direct"
    assert parser._normalize_transformation_type(
        "#{_dp('payload')}.to_s.upcase"
    ) == "formula"
    assert parser._normalize_transformation_type("literal") == "constant"


def make_minimal_recipe(
    blocks=None,
    code_overrides=None,
):
    code = {
        "uuid": "recipe-id",
        "as": "trigger-id",
        "provider": "workato_api_platform",
        "name": "receive_request",
        "input": {},
        "block": [] if blocks is None else blocks,
    }
    if code_overrides:
        code.update(code_overrides)

    return {
        "name": "Minimal recipe",
        "version": 1,
        "code": code,
    }


def test_missing_description_and_trigger_fields_are_optional():
    parser = WorkatoRecipeParser()
    recipe = make_minimal_recipe()
    recipe.pop("name")

    contract = parser.parse(recipe)

    assert contract.integration.description is None
    assert contract.trigger.inputs == []
    assert contract.trigger.outputs == []


def test_missing_provider_and_unknown_operation_are_preserved():
    parser = WorkatoRecipeParser()
    contract = parser.parse(
        make_minimal_recipe(
            [{"keyword": "action", "name": "future_operation"}]
        )
    )

    node = contract.nodes[0]
    assert node.provider is None
    assert node.operation == "future_operation"
    assert contract.dependencies == []


def test_unknown_workato_construct_is_marked_unsupported():
    contract = WorkatoRecipeParser().parse(
        make_minimal_recipe(
            [
                {
                    "number": 1,
                    "keyword": "future_control",
                    "name": "unknown",
                    "input": {},
                },
                {
                    "number": 2,
                    "keyword": "future_condition",
                    "input": {
                        "type": "compound",
                        "operand": "and",
                        "conditions": [
                            {
                                "lhs": "request.from_date",
                                "operand": "less_than",
                                "rhs": "today",
                            }
                        ],
                    },
                },
            ]
        )
    )

    assert contract.nodes[0].type == "unsupported"
    documentation = DocumentationGenerator().generate(contract)
    assert documentation.processing_flow[0].name == "Unsupported Workato step"
    assert documentation.processing_flow[1].name == (
        "Unsupported condition structure"
    )
    assert documentation.processing_flow[1].condition == (
        "request.from_date < today"
    )
    markdown = MarkdownRenderer().render(documentation)
    assert "UNKNOWN" not in markdown
    assert "Unknown" not in markdown


def test_invalid_response_status_is_skipped():
    parser = WorkatoRecipeParser()
    contract = parser.parse(
        make_minimal_recipe(
            code_overrides={
                "input": {
                    "response": {
                        "responses": [
                            {
                                "http_status_code": "not-a-status",
                                "body_schema": "[]",
                            }
                        ]
                    }
                }
            }
        )
    )

    assert contract.responses == []


def test_empty_condition_does_not_create_business_rule():
    parser = WorkatoRecipeParser()
    contract = parser.parse(
        make_minimal_recipe(
            [
                {
                    "number": 1,
                    "keyword": "if",
                    "input": {
                        "type": "compound",
                        "operand": "and",
                        "conditions": [],
                    },
                    "block": [],
                }
            ]
        )
    )

    assert contract.nodes[0].condition is not None
    assert contract.nodes[0].condition.rules == []
    assert contract.business_rules == []


def test_nested_if_extracts_its_own_rule():
    parser = WorkatoRecipeParser()
    contract = parser.parse(
        make_minimal_recipe(
            [
                {
                    "number": 1,
                    "keyword": "if",
                    "input": {
                        "type": "compound",
                        "operand": "and",
                        "conditions": [
                            {
                                "lhs": "outer",
                                "operand": "equals_to",
                                "rhs": "yes",
                            }
                        ],
                    },
                    "block": [
                        {
                            "number": 2,
                            "keyword": "if",
                            "input": {
                                "type": "compound",
                                "operand": "and",
                                "conditions": [
                                    {
                                        "lhs": "inner",
                                        "operand": "equals_to",
                                        "rhs": "active",
                                    }
                                ],
                            },
                            "block": [
                                {
                                    "number": 3,
                                    "keyword": "action",
                                    "provider": "logger",
                                    "name": "log_message",
                                }
                            ],
                        }
                    ],
                }
            ]
        )
    )

    assert len(contract.business_rules) == 1
    rule = contract.business_rules[0]
    assert rule.condition == "inner = active"
    assert rule.action == "log message"
    assert rule.source_node_id == "node-2"


def test_nested_try_catch_extracts_error_handling():
    parser = WorkatoRecipeParser()
    contract = parser.parse(
        make_minimal_recipe(
            [
                {
                    "number": 1,
                    "keyword": "if",
                    "input": {
                        "type": "compound",
                        "conditions": [],
                    },
                    "block": [
                        {
                            "number": 2,
                            "keyword": "try",
                            "block": [
                                {
                                    "number": 3,
                                    "keyword": "catch",
                                    "as": "nested-catch",
                                    "input": {
                                        "max_retry_count": "0",
                                        "retry_interval": "1",
                                    },
                                    "block": [
                                        {
                                            "number": 4,
                                            "keyword": "stop",
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ]
        )
    )

    assert len(contract.error_handling) == 1
    assert contract.error_handling[0].scope_node_id == "nested-catch"
    assert contract.error_handling[0].actions == ["stop"]


def test_empty_action_and_missing_datapills_produce_no_flows():
    parser = WorkatoRecipeParser()
    contract = parser.parse(
        make_minimal_recipe(
            [
                {
                    "number": 1,
                    "keyword": "action",
                    "provider": "gmail",
                    "name": "send_mail",
                    "input": {"to": "person@example.com"},
                }
            ]
        )
    )

    assert len(contract.nodes) == 1
    assert contract.nodes[0].inputs["to"] == "person@example.com"
    assert contract.data_flows == []


def test_formula_and_constant_inputs_are_classified_deterministically():
    parser = WorkatoRecipeParser()
    datapill = (
        "#{_dp('{\"pill_type\":\"output\","
        "\"provider\":\"workato_api_platform\","
        "\"line\":\"trigger-id\","
        "\"path\":[\"request\",\"value\"]}')}"
    )
    contract = parser.parse(
        make_minimal_recipe(
            [
                {
                    "number": 1,
                    "keyword": "action",
                    "provider": "gmail",
                    "name": "send_mail",
                    "input": {
                        "subject": datapill + ".to_s.upcase",
                        "body": "constant text",
                    },
                }
            ]
        )
    )

    assert len(contract.data_flows) == 1
    flow = contract.data_flows[0]
    assert flow.transformation.type == "formula"
    assert flow.transformation.expression == "request.value.to_s.upcase"
    assert parser._normalize_transformation_type("constant text") == "constant"


def test_duplicate_data_flows_are_removed():
    parser = WorkatoRecipeParser()
    datapill = (
        "#{_dp('{\"pill_type\":\"output\","
        "\"provider\":\"workato_api_platform\","
        "\"line\":\"trigger-id\","
        "\"path\":[\"request\",\"value\"]}')}"
    )
    contract = parser.parse(
        make_minimal_recipe(
            [
                {
                    "number": 1,
                    "keyword": "action",
                    "provider": "gmail",
                    "name": "send_mail",
                    "input": {"body": f"{datapill} {datapill}"},
                }
            ]
        )
    )

    assert len(contract.data_flows) == 1


def test_malformed_partial_blocks_are_skipped_or_defaulted():
    parser = WorkatoRecipeParser()
    contract = parser.parse(
        make_minimal_recipe(
            [
                None,
                "not a block",
                {},
                {
                    "number": "invalid",
                    "keyword": "action",
                    "provider": [],
                    "name": {"not": "an operation"},
                    "input": "not a mapping",
                    "block": "not a block list",
                },
                {
                    "keyword": "if",
                    "input": None,
                    "block": [],
                },
            ]
        )
    )

    assert len(contract.nodes) == 2
    assert contract.nodes[0].sequence == 1
    assert contract.nodes[0].provider is None
    assert contract.nodes[0].inputs == {}
    assert contract.nodes[1].type == "condition"
    assert contract.nodes[1].condition is None


def test_malformed_code_section_is_treated_as_empty():
    parser = WorkatoRecipeParser()
    contract = parser.parse({"code": "not an object"})

    assert contract.nodes == []
    assert contract.data_flows == []
    assert contract.dependencies == []