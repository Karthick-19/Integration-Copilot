# Integration Copilot — Recipe Intelligence

Turn exported Workato recipes into readable, source-grounded integration
documentation. Use the web UI, CLI, or REST API; optionally add analysis from
Groq or OpenAI.

The parser establishes facts in a versioned `SourceContract`. Deterministic
documentation is available without an AI provider. When requested, AI receives
a minimized, sanitized contract—not the raw recipe export.

## Features

- Parse Workato recipe JSON into a canonical contract.
- Generate concise, deterministic Markdown and structured JSON documentation
  from the same parsed contract.
- Document declared and observed inputs, response fields, business rules,
  processing paths, dependencies, retry behavior, and parser coverage.
- Summarize transformation groups and metrics while keeping complete
  source-to-target mappings in a collapsible appendix; distinguish common
  mappings from branch-specific overrides.
- Run separate heuristic audits for role mismatches, fixed list indexes,
  inconsistent key casing, and known source typos.
- Generate architecture and scenario-routing Mermaid diagrams plus an
  expandable detailed flow.
- Optionally add AI developer insights that must cite node IDs present in the
  bounded, sanitized contract.
- Use the CLI, FastAPI endpoints, or browser UI.
- Download the displayed analysis as Markdown or JSON from the web UI.

## Architecture

```text
Workato recipe JSON --> Workato parser --> SourceContract
                                               |
                                    Documentation analysis
                                               |
                              +----------------+----------------+
                              v                                 v
                    Shared Documentation              Optional sanitizer
                    + compact diagrams                  + projection
                              |                                 |
                              |                            AI provider
                              +----------------+----------------+
                                               v
                                        PipelineResult
                                      /      |       \
                                    CLI      API      Web UI
```

The canonical contract remains the full parsed representation. Display-only
normalization and grouping are applied to documentation views; they do not
rewrite the source contract. AI receives a bounded projection, and factual AI
claims are accepted only in structured insights with valid source-node
references.

## Requirements and installation

Python 3.10 or later is recommended.

```bash
git clone <repository-url>
cd integration-copilot
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

`requirements-dev.txt` installs runtime dependencies and pytest. For runtime
only, install `requirements.txt`.

## Configuration

The application reads configuration from its process environment when it
starts. It does **not** load `.env` files automatically. `.env.example` shows
the supported variable names; never commit a real `.env` file or API key.

For Groq:

```bash
export AI_PROVIDER=groq
export AI_MODEL="<model ID available to your Groq account>"
read -r -s -p "Groq API key: " GROQ_API_KEY; echo
export GROQ_API_KEY
```

For OpenAI:

```bash
export AI_PROVIDER=openai
export AI_MODEL="<model ID available to your OpenAI account>"
read -r -s -p "OpenAI API key: " OPENAI_API_KEY; echo
export OPENAI_API_KEY
```

Set these variables in the same terminal that starts the CLI or server. Restart
the server after changing them. `AI_MODEL` is shared by both providers;
`GROQ_MODEL` or `OPENAI_MODEL` can be used as provider-specific fallbacks.
OpenAI requests use `store=False`.

If AI is not configured, deterministic documentation still works. Provider
authentication, invalid-model, quota, connection, and service errors are
reported without returning provider response bodies or credentials.

## CLI

Run commands from the project root:

```bash
python -m cli analyze it_support.recipe.json
python -m cli analyze it_support.recipe.json --ai
python -m cli analyze it_support.recipe.json --format json
python -m cli analyze it_support.recipe.json --output docs.md
python -m cli analyze it_support.recipe.json --format json --output result.json
```

`--ai` requests optional AI analysis when a provider is configured. The JSON
output is the serialized pipeline result, including the contract,
documentation, AI status, optional analysis, and Markdown.

## REST API

Start the application:

```bash
uvicorn api.app:app --reload
```

- `GET /health` returns `{"status":"ok"}`.
- `POST /analyze` accepts a recipe object and an optional `include_ai` boolean:

```json
{
  "recipe": { "...": "Workato recipe JSON object" },
  "include_ai": false
}
```

The response contains `contract`, `documentation`, `analysis`, `markdown`,
`ai_status`, and optional `ai_error`. The `documentation` object is shared by
the Markdown and JSON outputs. AI factual claims are returned in
`analysis.insights`; each insight
must cite one or more node IDs present in the projected contract. Legacy
uncited prose fields remain empty. If an AI response cites unknown nodes, the
app rejects that response and still returns deterministic documentation with
an `invalid_response` status. Provider quota errors return HTTP 429; upstream authentication,
request, connection, and availability errors return safe messages with HTTP
502. Invalid API request bodies return validation errors.
AI provider requests use a 60-second timeout.

## Web UI

Start the server with the configuration above, then open
`http://127.0.0.1:8000`. Upload a `.json` Workato recipe and choose whether to
include AI analysis. After analysis, use **Download Markdown** or
**Download JSON**. The buttons save the server's actual pipeline result; the
browser does not regenerate documentation. The flow diagram is generated from
the canonical `SourceContract` and rendered locally with the vendored Mermaid
13.0.0 runtime. Markdown exports contain the Mermaid source.

## Deploy for free on Render

The root `render.yaml` defines one free Python web service, uses the `main`
branch, installs `requirements.txt`, binds Uvicorn to Render's `$PORT`, and
checks `/health`. `.python-version` keeps the deployment on Python 3.12, which
matches the tested runtime.

1. Push the repository to GitHub.
2. In the [Render Dashboard](https://dashboard.render.com/), choose **New →
   Blueprint** and connect `Karthick-19/Integration-Copilot`.
3. Review the `integration-copilot` service and confirm the **Free** plan, then
   apply the Blueprint.
4. When the deploy is live, open the service URL and check `/health` and `/`.

Deterministic analysis works without AI credentials. To enable AI later, add
`AI_PROVIDER`, the matching provider API key, and `AI_MODEL` (or
`GROQ_MODEL`/`OPENAI_MODEL`) under the service's **Environment** settings.
Never put provider keys in `render.yaml` or Git. AI provider usage is billed
or limited separately from Render hosting.

Render's free service spins down after 15 minutes without traffic and can take
about a minute to wake. Free services have ephemeral storage; this app does
not persist uploaded recipes. The public `/analyze` endpoint has no
authentication, so do not submit sensitive or production recipes to a public
deployment.

Keep the service on the Free plan and do not add paid resources. Render
includes 750 free instance hours per workspace per calendar month; bandwidth
and build usage limits also apply. If a payment method is attached, monitor
usage to avoid overages. See [Render's free-service terms](https://render.com/docs/free)
for current limits.

## Security and privacy

- AI is opt-in. With AI disabled, the app does not contact an AI provider.
- AI input is a minimized contract produced by `AISanitizer`, not the original
  recipe JSON. Known credential patterns, email addresses, URLs, and sensitive
  fields are redacted before the provider call.
- The Mermaid runtime is self-hosted; diagram data is not sent to a remote
  rendering service.
- Provider error responses do not include upstream response bodies.
- Do not upload production recipes unless you have reviewed their contents and
  the provider's data policies. Sanitization is defense in depth, not a
  substitute for reviewing sensitive integration data.
- The sample recipe is anonymized. Do not put keys in source, command history,
  screenshots, or chat.
- The app has no authentication or persistent storage. A public deployment
  exposes `/analyze` to unauthenticated requests; do not submit sensitive or
  production recipes.

## Limitations

- Input is exported Workato recipe JSON; other integration platforms are not
  supported.
- Workato export shapes can vary. Unsupported constructs are identified rather
  than interpreted as known behavior.
- AI analysis is optional, provider/model dependent, and may fail because of
  provider quotas, credentials, model availability, or network issues.
- AI-generated, source-cited insights can still be inaccurate; verify them
  against the deterministic documentation and source recipe.
- This is an analysis tool, not a Workato execution engine.

## Screenshots

These screenshots use the anonymized sample recipe:

![Recipe analysis overview](screenshots/01-recipe-analysis.png)

![Processing flow](screenshots/02-processing-flow.png)

![Business rules](screenshots/03-business-rules.png)

![Data flows](screenshots/04-data-flows.png)

![Full recipe analysis with AI](screenshots/06-full-ai-analysis.png)

## Tests

```bash
python -m pytest -v
```

The suite covers parsing, contract validation, documentation, AI sanitization
and adapters, the analysis pipeline, API behavior, CLI behavior, and error
handling. Live Groq analysis has been verified manually; OpenAI adapter tests
are mocked and do not require API credits.
