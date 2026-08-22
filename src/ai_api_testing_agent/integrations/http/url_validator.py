"""SSRF-resistant URL construction and DNS/IP validation."""

import asyncio
import ipaddress
import re
import socket
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import SplitResult, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.testing import ApiTestCase

_HOST_LABEL = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?<!-)$")
_PATH_PARAMETER = re.compile(r"\{([^{}]+)\}")
_EMBEDDED_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")


class HostResolver(Protocol):
    """DNS boundary injected in tests to prevent external resolution."""

    async def resolve(self, hostname: str, port: int) -> tuple[str, ...]: ...


class SystemHostResolver:
    """Resolve all addresses using the event loop's non-blocking DNS boundary."""

    async def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        try:
            info = await asyncio.get_running_loop().getaddrinfo(
                hostname,
                port,
                family=socket.AF_UNSPEC,
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            raise AppError(
                code="target_resolution_failed",
                safe_message="The target host could not be resolved.",
            ) from exc
        addresses = tuple(dict.fromkeys(str(item[4][0]).split("%", 1)[0] for item in info))
        if not addresses:
            raise AppError(
                code="target_resolution_failed",
                safe_message="The target host could not be resolved.",
            )
        return addresses


@dataclass(frozen=True, slots=True)
class UrlSecurityPolicy:
    """Server-owned target constraints."""

    app_env: str
    allow_private_networks: bool
    allowed_target_hosts: frozenset[str]


class SafeUrlBuilder:
    """Keep generated paths within one trusted, DNS-validated origin."""

    def __init__(self, resolver: HostResolver, policy: UrlSecurityPolicy) -> None:
        self._resolver = resolver
        self._policy = policy

    async def build_and_validate(self, base_url: str, test_case: ApiTestCase) -> str:
        base = _parse_url(base_url, allow_query=False)
        relative_path = _render_relative_path(test_case.relative_path, test_case.path_parameters)
        base_path = base.path.rstrip("/")
        final_path = f"{base_path}{relative_path}" or "/"
        query = urlencode(test_case.query_parameters)
        final_url = urlunsplit((base.scheme, base.netloc, final_path, query, ""))
        final = _parse_url(final_url, allow_query=True)
        if _origin(final) != _origin(base):
            raise _blocked("target_origin_mismatch", "The generated URL changed target origin.")
        await self._validate_host(final.hostname or "", _effective_port(final))
        return final_url

    async def validate_redirect(self, location: str, original_url: str) -> None:
        """Validate a redirect target before rejecting it; redirects are never followed."""
        original = _parse_url(original_url, allow_query=True)
        target = _parse_url(urljoin(original_url, location), allow_query=True)
        if _origin(target) != _origin(original):
            raise _blocked("redirect_origin_forbidden", "Cross-origin redirects are not allowed.")
        await self._validate_host(target.hostname or "", _effective_port(target))
        raise _blocked("redirects_disabled", "Redirect following is disabled.")

    async def _validate_host(self, hostname: str, port: int) -> None:
        normalized_host = _normalize_hostname(hostname)
        if normalized_host not in self._policy.allowed_target_hosts:
            raise _blocked("target_not_allowlisted", "The target host is not allowlisted.")
        addresses: tuple[str, ...]
        try:
            literal = ipaddress.ip_address(normalized_host)
            addresses = (str(literal),)
        except ValueError:
            addresses = await self._resolver.resolve(normalized_host, port)
        for address in addresses:
            try:
                ip = ipaddress.ip_address(address)
            except ValueError as exc:
                raise _blocked("invalid_resolved_address", "The target resolved unsafely.") from exc
            if _is_always_blocked(ip):
                raise _blocked(
                    "blocked_target_address", "The target resolves to a blocked address."
                )
            if _is_private_or_local(ip) and not self._private_exception_allowed(normalized_host):
                raise _blocked(
                    "blocked_target_address", "The target resolves to a blocked address."
                )

    def _private_exception_allowed(self, hostname: str) -> bool:
        return (
            self._policy.app_env in {"development", "test"}
            and self._policy.allow_private_networks
            and hostname in self._policy.allowed_target_hosts
        )


def _parse_url(url: str, *, allow_query: bool) -> SplitResult:
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise _blocked("malformed_target_url", "The target URL is malformed.") from exc
    if parsed.scheme not in {"http", "https"}:
        raise _blocked("invalid_target_scheme", "Only HTTP and HTTPS targets are allowed.")
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise _blocked("malformed_target_url", "The target URL is malformed.")
    if port is not None and port < 1:
        raise _blocked("malformed_target_url", "The target URL is malformed.")
    if parsed.fragment:
        raise _blocked("target_fragment_forbidden", "URL fragments are not allowed.")
    if not allow_query and parsed.query:
        raise _blocked("target_query_forbidden", "The target base URL cannot contain a query.")
    _normalize_hostname(parsed.hostname)
    _validate_path(parsed.path or "/")
    return parsed


def _normalize_hostname(hostname: str) -> str:
    value = hostname.rstrip(".").lower()
    try:
        ipaddress.ip_address(value)
        return value
    except ValueError:
        pass
    try:
        ascii_host = value.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise _blocked("malformed_target_host", "The target hostname is malformed.") from exc
    labels = ascii_host.split(".")
    if len(ascii_host) > 253 or any(not _HOST_LABEL.fullmatch(label) for label in labels):
        raise _blocked("malformed_target_host", "The target hostname is malformed.")
    return ascii_host


def _render_relative_path(path: str, parameters: Mapping[str, object]) -> str:
    if (
        not path.startswith("/")
        or path.startswith("//")
        or "?" in path
        or "#" in path
        or "\\" in path
        or _EMBEDDED_SCHEME.search(path)
    ):
        raise _blocked("invalid_relative_path", "The generated relative path is invalid.")
    placeholders = _PATH_PARAMETER.findall(path)
    if set(placeholders) != set(parameters):
        raise _blocked("invalid_path_parameters", "Generated path parameters do not match.")
    rendered = path
    for name in placeholders:
        raw_value = str(parameters[name])
        if raw_value in {".", ".."} or any(char in raw_value for char in "/\\\r\n"):
            raise _blocked("invalid_path_parameters", "A generated path parameter is invalid.")
        rendered = rendered.replace(f"{{{name}}}", quote(raw_value, safe="-._~"))
    _validate_path(rendered)
    return rendered


def _validate_path(path: str) -> None:
    if path.startswith("//"):
        raise _blocked("malformed_target_url", "The target URL path is malformed.")
    decoded = path
    for _ in range(3):
        decoded_next = unquote(decoded)
        if decoded_next == decoded:
            break
        decoded = decoded_next
    if "\\" in decoded or any(segment in {".", ".."} for segment in decoded.split("/")):
        raise _blocked("path_traversal_forbidden", "Path traversal is not allowed.")
    if any(ord(char) < 32 or ord(char) == 127 for char in decoded):
        raise _blocked("malformed_target_url", "The target URL contains control characters.")


def _origin(parsed: SplitResult) -> tuple[str, str, int]:
    return (parsed.scheme, _normalize_hostname(parsed.hostname or ""), _effective_port(parsed))


def _effective_port(parsed: SplitResult) -> int:
    return parsed.port or (443 if parsed.scheme == "https" else 80)


def _is_always_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        return _is_always_blocked(mapped)
    return ip.is_multicast or ip.is_unspecified or ip.is_reserved


def _is_private_or_local(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        return _is_private_or_local(mapped)
    return ip.is_private or ip.is_loopback or ip.is_link_local


def _blocked(code: str, message: str) -> AppError:
    return AppError(code=code, safe_message=message)
