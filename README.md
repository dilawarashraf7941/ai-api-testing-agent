# AI API Testing Agent

AI API Testing Agent is a security-conscious portfolio project intended to inspect OpenAPI
specifications, generate structured API tests with an LLM, execute approved tests safely, validate
responses, and produce readable reports.

## Current status

Phase 6 (professional reporting) is implemented. Existing execution and deterministic validation
results can be transformed into a canonical JSON report with `POST /api/v1/test-runs/report` or a
Markdown rendering of the same model with `POST /api/v1/test-runs/report.md`. Reporting is stateless:
it does not execute tests, call an LLM, make network requests, or persist reports.

## Architecture summary

The project is a modular FastAPI monolith using a `src` layout. Pydantic models define strict
domain contracts, Pydantic Settings provides environment-only configuration, and immutable policy
models centralize secure execution and redaction defaults. LLM and HTTP integrations are Protocol
interfaces only, allowing later implementations to remain replaceable and testable.

See [docs/architecture.md](docs/architecture.md) and [docs/security.md](docs/security.md).

## Local setup

Prerequisite: Python 3.12.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
uvicorn ai_api_testing_agent.main:app --reload
```

Open `http://127.0.0.1:8000/health` to verify liveness. Never place real secrets in committed files.

Inspect a specification with a multipart upload:

```powershell
curl.exe -X GET http://127.0.0.1:8000/api/v1/specs/inspect `
  -F "file=@tests/fixtures/openapi/valid-3.0.yaml;type=application/yaml"
```

Generation requires `LLM_API_KEY` and `LLM_MODEL` environment values. Prompts and generated output
are bounded, and generated methods remain limited to `GET`, `HEAD`, and `OPTIONS` unless application
policy explicitly enables state-changing methods.

Execution is blocked unless the target hostname is present in `ALLOWED_TARGET_HOSTS`. Private or
loopback fixture targets additionally require a development/test environment and
`ALLOW_PRIVATE_NETWORKS=true`; production continues to block private destinations.

Report status is deterministic: `ERROR` takes precedence when execution or validation errors exist
(and is also used for an empty run), followed by `FAIL` for validation failures, `BLOCKED` for
otherwise blocked tests, and `PASS` when every reported test passed. Target URLs are reduced to
origins without credentials, response excerpts are redacted and bounded, and transport headers are
never copied into reports. Markdown is a view of the canonical JSON model, not a second report model.

Run quality checks:

```powershell
pytest
ruff check .
ruff format --check .
mypy
```
