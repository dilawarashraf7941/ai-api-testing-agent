"""Validation and sanitization for untrusted generated HTTP headers."""

import re

from ai_api_testing_agent.domain.errors import AppError

_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
_FORBIDDEN_REQUEST_HEADERS = {
    "authorization",
    "connection",
    "content-length",
    "content-type",
    "cookie",
    "host",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "x-api-key",
}
_SENSITIVE_RESPONSE_HEADERS = {
    "authorization",
    "cookie",
    "proxy-authenticate",
    "proxy-authorization",
    "set-cookie",
    "www-authenticate",
    "x-api-key",
}


def validate_generated_headers(headers: dict[str, str]) -> dict[str, str]:
    """Return normalized safe headers or reject the request before transport."""
    validated: dict[str, str] = {}
    for name, value in headers.items():
        lowered = name.lower()
        if not _HEADER_NAME.fullmatch(name) or any(char in value for char in "\r\n\0"):
            raise AppError(
                code="invalid_generated_header",
                safe_message="A generated request header is malformed.",
            )
        if lowered in _FORBIDDEN_REQUEST_HEADERS or lowered.startswith("proxy-"):
            raise AppError(
                code="forbidden_generated_header",
                safe_message="A generated request header is protected.",
            )
        validated[name] = value
    return validated


def sanitize_response_headers(headers: dict[str, str]) -> dict[str, str]:
    """Omit credentials, cookies, and proxy authentication metadata."""
    return {
        name: value
        for name, value in headers.items()
        if name.lower() not in _SENSITIVE_RESPONSE_HEADERS and not name.lower().startswith("proxy-")
    }
