import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from pydantic import ValidationError

from ai.config import AISettings
from ai.errors import AIProviderError
from application.pipeline import AnalysisPipeline


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="integration-copilot",
        description="Analyze a Workato recipe and generate documentation.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    analyze = commands.add_parser(
        "analyze",
        help="Parse a recipe and generate documentation.",
    )
    analyze.add_argument("recipe", type=Path, help="Path to a Workato recipe JSON file.")
    analyze.add_argument(
        "--ai",
        action="store_true",
        help="Include AI analysis when an AI provider is configured.",
    )
    analyze.add_argument(
        "--output",
        type=Path,
        help="Write the result to this file instead of standard output.",
    )
    analyze.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    pipeline: AnalysisPipeline | None = None,
) -> int:
    args = _build_parser().parse_args(argv)

    if args.output is not None and args.recipe.resolve() == args.output.resolve():
        print(
            "Error: output path must not overwrite the recipe file.",
            file=sys.stderr,
        )
        return 2

    try:
        if pipeline is None:
            ai_analyzer = (
                AISettings.from_env().create_analyzer()
                if args.ai
                else None
            )
            pipeline = AnalysisPipeline(ai_analyzer=ai_analyzer)

        result = pipeline.analyze_file(
            args.recipe,
            include_ai=args.ai,
        )
    except FileNotFoundError:
        print(f"Error: recipe file not found: {args.recipe}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as error:
        if args.ai:
            message = (
                "Error: invalid JSON while processing the recipe or AI response"
            )
        else:
            message = "Error: invalid JSON in recipe"
        print(
            f"{message} at line {error.lineno}, column {error.colno}: "
            f"{error.msg}",
            file=sys.stderr,
        )
        return 2
    except OSError as error:
        print(f"Error: unable to read or write a file: {error}", file=sys.stderr)
        return 2
    except AIProviderError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (TypeError, ValueError, ValidationError) as error:
        print(f"Error: analysis failed: {error}", file=sys.stderr)
        return 1

    if args.format == "json":
        output = result.model_dump_json(indent=2) + "\n"
    else:
        output = result.markdown

    if args.output is None:
        sys.stdout.write(output)
    else:
        try:
            args.output.write_text(output, encoding="utf-8")
        except OSError as error:
            print(f"Error: unable to write output file: {error}", file=sys.stderr)
            return 2
        print(f"Wrote {args.format} output to {args.output}")

    if args.ai and result.ai_status == "unavailable":
        print(
            "AI was requested but is unavailable; deterministic documentation "
            "was generated.",
            file=sys.stderr,
        )
    return 0
