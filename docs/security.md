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
- Uploaded specifications will use bounded parsing and validation; remote references will be
  rejected by default.
- Raw authorization headers, cookies, API keys, and configured secret values must be redacted.

Phase 1 defines these configuration and policy contracts. It intentionally contains no OpenAPI
parsing, outbound HTTP, LLM calls, test execution, or report generation.

