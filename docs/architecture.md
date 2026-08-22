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

Future phases will add, in order, bounded OpenAPI ingestion, strict structured test generation,
policy-controlled execution, deterministic validation, sanitized failure explanations, and report
rendering. Pass/fail decisions will remain deterministic; an LLM may propose declarative cases and
explain sanitized failures but will not execute code or override safety policy.

There is no database, frontend, worker, authentication system, or autonomous loop in the MVP
foundation.
