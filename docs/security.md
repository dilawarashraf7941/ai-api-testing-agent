# Security defaults

Security controls are domain requirements, not optional implementation details.

- Secrets come from environment-backed settings and are represented with `SecretStr`.
- Settings and secret values must never be serialized to logs or API responses.
- Public errors use stable codes and safe messages; internal exception text is not returned.
- Private, loopback, link-local, multicast, and metadata-service network targets are blocked by
  default.
- Allowed target hosts default to an empty explicit allowlist.
- Only `GET`, `HEAD`, and `OPTIONS` are enabled by default.
- State-changing methods require explicit configuration. `DELETE` requires a separate opt-in.
- Redirects default to disabled, all timeouts are bounded, and response/request/run limits are
  configured centrally.
- LLM output will be treated as untrusted structured data and strictly schema-validated.
- Generated code will never be evaluated or executed.
- Generation accepts only a fixed assertion union and rejects unknown fields, executable-code-like
  content, protected headers, unknown operations, absolute or mismatched paths, and disallowed
  methods. `TRACE` and `CONNECT` are never permitted.
- Prompt input omits untrusted summaries, descriptions, and examples. Prompt and output sizes,
  operations, tests per operation, total tests, and malformed-output retries are bounded.
- Uploaded specifications use file-size, operation-count, reference-depth, and structural-complexity
  limits. YAML uses `safe_load`; unsupported tags and non-JSON-compatible values are rejected.
- Only local JSON Pointer references beginning with `#/` are accepted. HTTP(S), filesystem, and
  `file://` references are rejected, circular references are detected, and no reference is fetched.
- Raw authorization headers, cookies, API keys, and configured secret values must be redacted.
- Execution requires an explicit hostname allowlist and validates every final URL plus all resolved
  IP addresses. Production blocks private, loopback, link-local, multicast, unspecified, reserved,
  and IPv4-mapped private destinations. Test/development private access requires a separate opt-in.
- Generated paths cannot replace the trusted origin, traverse directories, embed schemes, or supply
  protocol-relative URLs. Redirects are inspected but never followed.
- Generated headers cannot override credentials, host/framing/connection headers, proxy headers, or
  content type. Server-configured authorization is write-only and omitted from logs and results.
- Request counts, concurrency, JSON body bytes, response bytes, response excerpts, and all timeout
  categories are bounded. The HTTP client uses `trust_env=False`.
- Response validation operates only on the bounded Phase 4 capture and cannot make network or LLM
  calls. Its JSON paths allow only dotted object keys and numeric array indexes (for example,
  `$.items[0].id`). Assertions are a fixed discriminated union; arbitrary expressions are rejected.
- Untrusted regular expressions have a 256-character limit, reject high-risk constructs, and run
  with a time limit. Schema features that cannot be safely or accurately supported are explicitly
  skipped rather than treated as successful validation.
- Reporting has no HTTP or LLM dependency and does not persist output. It omits response headers and
  internal response bodies, reduces targets to credential-free origins, removes configured secret
  values before truncating excerpts, bounds excerpts again at the report boundary, strips control
  characters, and replaces traceback-like failure details with a safe message.

Phase 6 adds canonical JSON and derived Markdown reporting. It intentionally contains no AI
explanations or persistence. Tests use fixtures and fakes and never contact the public internet.

## Supply-chain and delivery checks

- Runtime, development, and security dependencies are separated in `pyproject.toml` and directly
  pinned. `pip-audit` checks the installed dependency graph against known vulnerability advisories.
- Gitleaks scans repository content and history for likely credentials. It complements `.gitignore`
  and code review; it cannot prove that arbitrary business data is non-sensitive.
- CI needs no OpenAI or target credential. Workflow permissions are read-only and no secrets are
  printed by project commands.
- `.dockerignore` excludes Git metadata, local environments, caches, tests, coverage, reports, and
  `.env` files. The runtime image uses a non-root account and includes only installed wheels.

## Residual risks

- DNS validation and TCP connection are separate operations; transport-level IP pinning is not yet
  implemented, leaving a DNS rebinding race.
- Application checks do not replace a production egress firewall, reverse-proxy request limits,
  authentication, or distributed rate limiting.
- Dependency and secret scanners can have false negatives and require routine version/database
  updates.
- Report redaction knows configured secrets and protected transport headers, not every possible
  sensitive value in arbitrary business response bodies.
- The base image tag is maintained and intentionally receives upstream patch refreshes; deployments
  requiring byte-for-byte image reproduction should additionally pin an approved image digest.
