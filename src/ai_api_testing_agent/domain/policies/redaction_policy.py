"""Central policy for removing secrets from textual output."""

from pydantic import BaseModel, ConfigDict, Field, SecretStr

REDACTED = "[REDACTED]"


class RedactionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    sensitive_headers: frozenset[str] = frozenset(
        {"authorization", "cookie", "proxy-authorization", "set-cookie", "x-api-key"}
    )
    secret_values: tuple[SecretStr, ...] = Field(default=(), exclude=True)

    def redact_text(self, value: str) -> str:
        result = value
        for secret in self.secret_values:
            raw_secret = secret.get_secret_value()
            if raw_secret:
                result = result.replace(raw_secret, REDACTED)
        return result

    def redact_headers(self, headers: dict[str, str]) -> dict[str, str]:
        return {
            name: REDACTED if name.lower() in self.sensitive_headers else self.redact_text(value)
            for name, value in headers.items()
        }
