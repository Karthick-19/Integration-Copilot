# Changelog

## 1.0.0 — 2026-12-29

### Added

- Workato recipe parsing and versioned canonical `SourceContract`.
- Deterministic Markdown documentation for recipe flow, rules, data flows,
  dependencies, error handling, and responses.
- Optional sanitized AI analysis with Groq and OpenAI adapters.
- CLI, FastAPI API, browser UI, and Markdown/JSON downloads.
- Provider-aware errors, environment-based configuration, and test coverage for
  parser, contract, documentation, AI, pipeline, API, and CLI behavior.

### Security and privacy

- Replaced identifying values in the sample recipe with example placeholders.
- Added environment-file and virtual-environment exclusions.
- AI receives minimized sanitized contract data rather than raw recipe JSON.
