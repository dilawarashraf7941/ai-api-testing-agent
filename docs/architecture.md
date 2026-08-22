# Architecture

AI API Testing Agent uses a small modular-monolith architecture:

```text
FastAPI routes
    -> application services (later phases)
        -> domain contracts and security policies
        -> LLM provider interface
        -> outbound HTTP client interface
```

Routes remain thin. Pydantic v2 models define data exchanged across boundaries. Configuration is
loaded centrally through Pydantic Settings. External systems are represented by typed Protocols so
they can be replaced by safe implementations and deterministic test doubles.

The ingestion service performs bounded JSON or safe YAML parsing, validates the supported OpenAPI
structure, resolves local JSON Pointer references with depth/cycle/complexity limits, and normalizes
operations into strict Pydantic contracts. It never accesses the network or filesystem to resolve a
reference.

The generation service sends only minimal normalized operation data through a provider-neutral
interface. The OpenAI adapter uses the official SDK's Pydantic structured-output parsing. The
application then validates the serialized provider response again and enforces operation identity,
relative paths, HTTP methods, assertion types, content safety, and generation limits.

The execution service composes a server-owned method policy, final-URL builder, DNS/IP validator,
header policy, concurrency/request budgets, and a bounded `httpx` transport. The transport disables
redirect following and ambient proxy settings. Execution results contain only sanitized metadata
and bounded response excerpts; they do not determine test correctness. The deterministic validation
service consumes that single bounded capture without another request. It checks status, JSON media
type and parsing, a deliberately limited OpenAPI response-schema subset, and the fixed assertion
DSL. Validation never calls an LLM.

The reporting service is a pure, stateless transformation over test cases plus their existing
execution and validation results. A strict Pydantic model is the canonical representation returned
as JSON. Markdown is rendered only from that canonical model. Overall status precedence is `ERROR`
(execution/validation errors or an empty run), `FAIL` (validation failure), `BLOCKED` (blocked with
no failure/error), then `PASS`. Reports are returned to the caller and are not automatically stored.

Future phases may add sanitized failure explanations. Pass/fail decisions remain deterministic;
an LLM may propose declarative cases and
explain sanitized failures but will not execute code or override safety policy.

There is no database, frontend, worker, authentication system, or autonomous loop in the MVP
foundation.

## Packaging and delivery

The container uses a multi-stage Python 3.12 slim build. The builder creates an application wheel;
the runtime installs from that wheel, contains no source checkout or test suite, and runs Uvicorn as
an unprivileged user. Runtime configuration and secrets are injected after the image is built. The
container exposes port 8000 and checks `/health` without adding a command-line HTTP dependency.

GitHub Actions reproduces the project quality gates on pushes and pull requests: Ruff, mypy, pytest
with coverage, `pip-audit`, Gitleaks, and a production Docker build. Tests use fake boundaries and
need no provider credential. This pipeline builds and verifies artifacts but does not deploy them.

## Deployment boundaries

The service is stateless and designed to sit behind a TLS-terminating reverse proxy. Production
operators remain responsible for authentication at the edge, distributed rate limiting, egress
firewalling, resource limits, secret injection, telemetry retention, and secure report storage.
Application URL controls complement rather than replace network-level egress policy.
