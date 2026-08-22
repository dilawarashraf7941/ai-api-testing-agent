# AI API Testing Agent

A security-focused FastAPI service that turns OpenAPI specifications into structured AI-generated
tests, executes approved requests, validates responses deterministically, and produces canonical
JSON and Markdown reports.

## Problem

API testing from OpenAPI specifications is often manual, repetitive, and difficult to scale safely.
Generating inputs is only part of the problem: a useful system must constrain untrusted model
output, prevent unsafe network access, bound execution, validate results without AI judgment, and
avoid leaking credentials into reports.

## Solution

```text
OpenAPI JSON/YAML
       |
       v
Bounded ingestion and local $ref resolution
       |
       v
Structured LLM test generation
       |
       v
Server-owned security policy
       |
       v
SSRF-aware bounded HTTP execution
       |
       v
Deterministic validation
       |
       v
Canonical JSON report --> Markdown view
```

The LLM proposes declarative test cases through a strict schema. Application code owns every safety
decision and every pass/fail result.

## Key Features

- OpenAPI 3.0 and 3.1 ingestion from JSON or YAML
- Bounded parsing and secure local JSON Pointer `$ref` resolution
- OpenAI structured-output test generation with strict post-validation
- Declarative test cases and a fixed assertion DSL
- Explicit hostname allowlists and SSRF-aware URL/IP checks
- Redirect, header, request-count, concurrency, timeout, and body-size controls
- Deterministic status, JSON, response-schema, and assertion validation
- Canonical JSON reports and Markdown rendered from the same report model
- Central configuration and secret redaction
- Automated tests with fake providers and an in-process API fixture
- Non-root multi-stage Docker image and GitHub Actions CI

## Architecture

```text
FastAPI routes (thin HTTP boundary)
  |
  +-- OpenApiInspector ------> normalized operation contracts
  +-- TestCaseGenerator -----> LLM provider protocol / OpenAI adapter
  +-- TestExecutor ----------> URL policy + HTTP client protocol / httpx adapter
  +-- ResponseValidator -----> deterministic checks only
  +-- ReportBuilder ---------> canonical report model
                                 |
                                 +--> JSON
                                 +--> MarkdownReportRenderer

Cross-cutting: Pydantic Settings, strict domain models, execution policy,
               header policy, content policy, and redaction policy
```

This is a stateless modular monolith. External boundaries are typed interfaces so tests can replace
them with deterministic fakes.

## Security

- Blocks private, loopback, link-local, reserved, multicast, and metadata-service destinations by
  default; target hostnames require an explicit allowlist.
- Validates generated paths, final URLs, DNS results, redirects, and HTTP methods.
- Never follows redirects and disables ambient proxy configuration.
- Protects authorization, cookie, host, connection, framing, and proxy headers.
- Bounds uploaded specifications, prompts, model output, requests, concurrency, response bodies,
  response excerpts, reference depth, and structural complexity.
- Treats LLM output as untrusted structured data and validates it again after provider parsing.
- Uses safe YAML loading and refuses external or filesystem `$ref` targets.
- Never evaluates arbitrary code, expressions, templates, or model-generated executables.
- Makes pass/fail decisions with deterministic application code only.
- Removes configured secrets before truncating report excerpts.

See [the security model](docs/security.md) for controls and honest limitations.

## Tech Stack

Python 3.12, FastAPI, Pydantic v2, Pydantic Settings, OpenAI SDK, httpx, PyYAML,
jsonschema, pytest, Ruff, mypy, Docker, and GitHub Actions.

## Quick Start

Prerequisite: Python 3.12.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
python -m uvicorn ai_api_testing_agent.main:app --reload
```

Set `LLM_API_KEY` and `LLM_MODEL` in the untracked `.env` file only when using test generation.
Never commit that file. Confirm the service is live:

```powershell
curl.exe http://127.0.0.1:8000/health
```

Inspect the safe example specification:

```powershell
curl.exe -X GET http://127.0.0.1:8000/api/v1/specs/inspect `
  -F "file=@examples/openapi.yaml;type=application/yaml"
```

Generate cases with `POST /api/v1/test-cases/generate` using the same multipart file field.
Execution uses `POST /api/v1/test-runs/execute` and remains blocked until the target hostname is in
`ALLOWED_TARGET_HOSTS`. Reporting accepts existing results at `POST /api/v1/test-runs/report`;
append `.md` for the stateless Markdown representation.

The complete request shapes and workflow are documented in [docs/usage.md](docs/usage.md). FastAPI
also publishes interactive OpenAPI documentation at `/docs` in the default configuration.

## Testing

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

The final local verification passes 170 tests. Tests use fakes and an in-process fixture; they do
not require an OpenAI key or public network access.

## Docker

```powershell
docker build -t ai-api-testing-agent:local .
docker run --rm -p 8000:8000 --name ai-api-testing-agent ai-api-testing-agent:local
```

Pass configuration at runtime with `--env-file .env`; the file is excluded from the build context
and image. The image uses Python 3.12 slim, installs a built wheel, runs as a non-root user, and has
a `/health` health check.

## CI/CD

The GitHub Actions workflow runs on pushes and pull requests. It installs the isolated project,
checks Ruff formatting and lint, runs strict mypy and pytest with coverage, audits installed Python
dependencies with `pip-audit`, scans Git history/content with Gitleaks, and builds the production
container. It requires no real API key.

## Security Limitations

- DNS is validated before connection, but this MVP does not pin the validated IP at the transport
  layer. A sophisticated DNS rebinding race remains possible.
- Private-network opt-in is intended only for controlled development/test fixtures and is rejected
  in production.
- Authentication support is limited to one server-configured authorization value; generated tests
  cannot control protected headers.
- OpenAPI response-schema validation intentionally skips unsupported or ambiguous keywords rather
  than claiming success.
- There is no persistence, run history, user isolation, background execution, or rate limiter shared
  across multiple service replicas.
- Reports can redact configured secrets and protected transport headers, but cannot identify every
  sensitive business-domain value inside arbitrary response data.

## Project Structure

```text
src/ai_api_testing_agent/
  api/             FastAPI routes, dependencies, safe errors
  config/          settings and logging
  domain/          strict models and security policies
  integrations/    OpenAI and HTTP boundary adapters
  services/        ingestion, generation, execution, validation, reporting
tests/              deterministic unit and integration tests
examples/           safe OpenAPI and report examples
docs/               architecture, security, and usage
.github/workflows/  CI pipeline
Dockerfile          production container build
```

## Example

The included [example OpenAPI specification](examples/openapi.yaml) describes `GET /pets`. A typical
workflow inspects that operation, generates a declarative case expecting HTTP 200 and an `items`
array, executes it only against an allowlisted host, validates the bounded JSON response, and emits:

```json
{
  "status": "PASS",
  "summary": {
    "total_tests": 1,
    "passed": 1,
    "failed": 0,
    "blocked": 0,
    "skipped": 0,
    "execution_errors": 0,
    "validation_errors": 0
  }
}
```

See [the complete safe sample report](examples/sample-report.json).

## Future Improvements

- Transport-level IP pinning after DNS validation
- Persistent run history and audit records
- Background execution for long test runs
- Richer server-owned authentication strategies
- Pull-request annotations for API contract regressions
- Mutation testing and explicitly opt-in performance testing

## License

Licensed under the [MIT License](LICENSE).
