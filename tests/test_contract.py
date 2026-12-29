import json
from pathlib import Path

from app.models.contract import SourceContract

from pathlib import Path

from parsers.workato.recipe_parser import WorkatoRecipeParser


RECIPE_PATH = Path("it_support.recipe.json")


FIXTURE_PATH = (
    Path(__file__).parent / "fixtures" / "sample_contract.json"
)


def load_fixture() -> dict:
    with open(FIXTURE_PATH, "r", encoding="utf-8") as file:
        return json.load(file)


def test_valid_source_contract():
    data = load_fixture()

    contract = SourceContract.model_validate(data)

    assert contract.contract_version == "1.0"
    assert contract.source.platform == "workato"
    assert contract.integration.name == "IT Support"
    assert contract.trigger.type == "api"

    assert len(contract.nodes) == 3

def test_data_flow():
    data = load_fixture()

    print("INPUT KEYS:", data.keys())

    contract = SourceContract.model_validate(data)

    print("MODEL FIELDS:", contract.model_fields_set)
    print("MODEL DUMP:", contract.model_dump())

    assert len(contract.data_flows) == 1

def test_dependency():
    data = load_fixture()

    data["dependencies"] = [
        {
            "type": "application",
            "name": "Employee Registry",
            "provider": "google_sheets",
            "reference": "employee_registry"
        }
    ]

    contract = SourceContract.model_validate(data)

    assert len(contract.dependencies) == 1
    assert contract.dependencies[0].type == "application"
    assert contract.dependencies[0].provider == "google_sheets"

def test_business_rule():
    data = load_fixture()

    data["business_rules"] = [
        {
            "id": "rule-1",
            "condition": "number_of_leaves > 2",
            "action": "Notify manager and HR",
            "source_node_id": "condition-5"
        }
    ]

    contract = SourceContract.model_validate(data)

    assert len(contract.business_rules) == 1
    assert contract.business_rules[0].condition == "number_of_leaves > 2"
    assert contract.business_rules[0].action == "Notify manager and HR"
    assert contract.business_rules[0].source_node_id == "condition-5"

def test_error_handling():
    data = load_fixture()

    data["error_handling"] = [
        {
            "scope_node_id": "try-1",
            "strategy": "catch",
            "retry": {
                "enabled": True,
                "max_attempts": 3,
                "interval": 60
            },
            "actions": [
                "log_error",
                "return_error"
            ]
        }
    ]

    contract = SourceContract.model_validate(data)

    assert len(contract.error_handling) == 1

    error_handling = contract.error_handling[0]

    assert error_handling.scope_node_id == "try-1"
    assert error_handling.strategy == "catch"
    assert error_handling.retry.enabled is True
    assert error_handling.retry.max_attempts == 3
    assert error_handling.retry.interval == 60
    assert error_handling.actions == ["log_error", "return_error"]

def test_response():
    data = load_fixture()

    data["responses"] = [
        {
            "status_code": 200,
            "type": "success",
            "body": {
                "message": "Ticket created successfully",
                "ticket_id": "INC-123"
            },
            "source_node_id": "response-2"
        }
    ]

    contract = SourceContract.model_validate(data)

    assert len(contract.responses) == 1

    response = contract.responses[0]

    assert response.status_code == 200
    assert response.type == "success"
    assert response.body["message"] == "Ticket created successfully"
    assert response.body["ticket_id"] == "INC-123"
    assert response.source_node_id == "response-2"

def test_parse_it_support_recipe():
    parser = WorkatoRecipeParser()

    contract = parser.parse_file(RECIPE_PATH)

    assert contract.contract_version == "1.0"

    assert contract.source.platform == "workato"
    assert contract.source.source_type == "recipe"
    assert contract.source.source_version == 9

    assert contract.integration.name == "IT support"
    assert contract.integration.version == 9
    assert contract.integration.concurrency == 1

    assert contract.trigger.type == "api"
    assert contract.trigger.provider == "workato_api_platform"
    assert contract.trigger.operation == "receive_request"

    input_names = [
        field.name
        for field in contract.trigger.inputs
    ]

    assert input_names == [
        "emp_id",
        "issue_type",
        "issue_description",
        "priority",
        "requested_by",
    ]