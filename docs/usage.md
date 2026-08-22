# Usage

## Configuration

Copy `.env.example` to the ignored `.env` file for local development. Configuration is loaded by
Pydantic Settings. The important groups are:

- `LLM_*`: provider, key, model, timeout, prompt/output limits, and retry count.
- `HTTP_*`: connect/read/write/pool timeouts and request/response size limits.
- `MAX_*`: specification, endpoint, generated-test, request, and concurrency budgets.
- `ALLOWED_TARGET_HOSTS`: comma-separated hostnames that execution may contact.
- `ALLOWED_HTTP_METHODS`: permitted methods; defaults to `GET,HEAD,OPTIONS`.
- `ALLOW_PRIVATE_NETWORKS`: development/test-only opt-in for controlled private fixtures.
- `TARGET_API_AUTHORIZATION`: optional server-owned target credential.
- `REPORT_RESPONSE_EXCERPT_BYTES`: final report excerpt bound.

Secrets must be supplied at runtime and must not be placed in source, examples, command history, or
committed configuration.

## Complete Workflow

### 1. Inspect an OpenAPI document

`GET /api/v1/specs/inspect` accepts a multipart `file` containing `.json`, `.yaml`, or `.yml` data.
The service validates OpenAPI 3.0/3.1 structure, resolves local JSON Pointer references, and returns
normalized operations. It does not fetch remote references.

```powershell
curl.exe -X GET http://127.0.0.1:8000/api/v1/specs/inspect `
  -F "file=@examples/openapi.yaml;type=application/yaml"
```

### 2. Generate declarative tests

Configure `LLM_API_KEY` and `LLM_MODEL`, then upload the same specification:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/test-cases/generate `
  -F "file=@examples/openapi.yaml;type=application/yaml"
```

The provider returns structured data only. The application revalidates operation identity, method,
relative path, headers, assertions, and limits. This step does not execute a test.

### 3. Execute approved tests

Set `ALLOWED_TARGET_HOSTS` to the exact target hostname. Submit generated test cases and a base URL
to `POST /api/v1/test-runs/execute`; its body follows the `ExecutionRequest` schema shown in `/docs`.
Execution checks policy, resolves and validates the target, applies the request budget, and returns
transport outcomes. Redirects are inspected but never followed.

The execution endpoint does not evaluate assertions. Deterministic response validation is exposed
as a reusable application service in this MVP rather than a public orchestration endpoint.

### 4. Build a report

Submit the original test case together with its existing execution and validation result to
`POST /api/v1/test-runs/report`. Run metadata and specification counts are included in the strict
`ReportRequest`. Send the identical request to `POST /api/v1/test-runs/report.md` for Markdown.

Reporting performs no execution, network request, LLM call, or persistence. The exact request schema
is available in the generated FastAPI document at `/openapi.json`.

## Supported OpenAPI Behavior

- OpenAPI 3.0.x and 3.1.x JSON/YAML documents.
- Paths, operations, parameters, request bodies, responses, and security declarations are
  normalized without inventing missing values.
- Local references beginning with `#/` are supported with depth, cycle, and complexity bounds.
- External URLs, filesystem paths, unsupported YAML tags, circular references, and malformed or
  excessively large documents are rejected.
- Response schemas use a safe practical subset. OpenAPI 3.0 `nullable` is adapted; unsupported,
  unresolved, unsafe, or ambiguous keywords are explicitly marked skipped/unavailable.

## Validation and Reports

Validation checks expected HTTP status, JSON media type/parsing, supported response-schema rules,
and the fixed `status_equals`, `field_exists`, `field_type`, `numeric_min`, `numeric_max`, and
`string_pattern` assertions. JSON paths allow dotted properties and numeric array indexes, such as
`$.items[0].id`.

Report status precedence is `ERROR`, `FAIL`, `BLOCKED`, then `PASS`. An empty run is `ERROR` because
there is no successful test evidence. JSON is canonical; Markdown contains no separate logic.

## Deployment Considerations

- Run the container behind a trusted TLS-terminating reverse proxy.
- Keep production `ALLOW_PRIVATE_NETWORKS=false` and use a narrow hostname allowlist.
- Inject secrets with the deployment platform's secret manager, not committed environment files.
- Restrict container egress at the platform layer in addition to application validation.
- Set CPU, memory, process, and request-size limits at the orchestrator or reverse proxy.
- Add centralized rate limiting before exposing the service to untrusted callers.
- Reports are returned synchronously and not stored; the caller owns secure retention.

## Known Limitations

The MVP does not pin a validated DNS address to the subsequent TCP connection, so a DNS rebinding
race is not fully eliminated. It supports one server-owned target authorization value, not arbitrary
authentication workflows. Schema coverage is deliberately partial, runs are synchronous, and there
is no persistence, multi-user isolation, distributed quota, or automatic orchestration across the
generation, execution, validation, and reporting boundaries.
