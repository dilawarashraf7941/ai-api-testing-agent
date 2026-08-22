# AI API Testing Agent

AI API Testing Agent is a security-conscious portfolio project intended to inspect OpenAPI
specifications, generate structured API tests with an LLM, execute approved tests safely, validate
responses, and produce readable reports.

## Current status

Phase 1 (foundation and contracts) is implemented. The application currently exposes only
`GET /health`. It does **not** parse OpenAPI documents, call an LLM, make outbound HTTP requests,
generate tests, or create reports.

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

Run quality checks:

```powershell
pytest
ruff check .
ruff format --check .
mypy
```

