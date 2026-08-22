"""Central logging with defense-in-depth secret redaction."""

import logging
from collections.abc import Iterable

from ai_api_testing_agent.config.settings import Settings

REDACTED = "[REDACTED]"


class SecretRedactionFilter(logging.Filter):
    """Redact configured secret strings from messages and arguments."""

    def __init__(self, secrets: Iterable[str]) -> None:
        super().__init__()
        self._secrets = tuple(secret for secret in secrets if secret)

    def _redact(self, value: object) -> object:
        if not isinstance(value, str):
            return value
        for secret in self._secrets:
            value = value.replace(secret, REDACTED)
        return value

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._redact(arg) for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: self._redact(value) for key, value in record.args.items()}
        return True


def configure_logging(settings: Settings) -> None:
    """Configure concise logging without serializing application settings."""
    secret_values = []
    if settings.llm_api_key is not None:
        secret_values.append(settings.llm_api_key.get_secret_value())
    if settings.target_api_authorization is not None:
        secret_values.append(settings.target_api_authorization.get_secret_value())
    handler = logging.StreamHandler()
    handler.addFilter(SecretRedactionFilter(secret_values))
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(settings.log_level)
