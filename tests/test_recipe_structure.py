import json
from pathlib import Path


RECIPE_PATH = Path(
    "it_support.recipe.json"
)


def print_blocks(
    blocks,
    level=0,
):
    indent = "  " * level

    for block in blocks:

        print(
            f"{indent}"
            f"number={block.get('number')} | "
            f"keyword={block.get('keyword')} | "
            f"provider={block.get('provider')} | "
            f"name={block.get('name')} | "
            f"as={block.get('as')}"
        )

        nested_blocks = block.get(
            "block",
            [],
        )

        if nested_blocks:
            print_blocks(
                nested_blocks,
                level + 1,
            )


def test_inspect_recipe_structure():

    with RECIPE_PATH.open(
        "r",
        encoding="utf-8",
    ) as file:
        recipe = json.load(file)

    blocks = (
        recipe["code"]["block"]
    )

    print(
        "\n=== WORKATO RECIPE STRUCTURE ==="
    )

    print_blocks(blocks)

    assert blocks