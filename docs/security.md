# Security defaults

Security controls are domain requirements, not optional implementation details.

- Secrets come from environment-backed settings and are represented with `SecretStr`.
- Settings and secret values must never be serialized to logs or API responses.
- Public errors use stable codes and safe messages; internal exception text is not returned.
- Private, loopback, link-local, multicast, and metadata-service network targets will be blocked by
  default when execution is implemented.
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

Phase 3 adds one configured OpenAI provider for structured test generation. It intentionally
contains no target-API HTTP requests, test execution, response validation, failure explanations, or
report generation. The default test suite uses fakes and never calls a paid provider.
