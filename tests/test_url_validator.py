"""SSRF, origin, path, and redirect policy tests."""

from collections.abc import Mapping

import pytest

from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.http import HttpMethod
from ai_api_testing_agent.domain.models.testing import ApiTestCase
from ai_api_testing_agent.integrations.http.url_validator import (
    SafeUrlBuilder,
    UrlSecurityPolicy,
)


class FakeResolver:
    def __init__(self, addresses: Mapping[str, tuple[str, ...]]) -> None:
        self.addresses = addresses
        self.calls: list[str] = []

    async def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        self.calls.append(hostname)
        return self.addresses.get(hostname, ("93.184.216.34",))


def _case(path: str = "/pets", **updates: object) -> ApiTestCase:
    values: dict[str, object] = {
        "id": "case-1",
        "name": "Safe request",
        "operation_reference": f"GET {path}",
        "operation_id": "operation",
        "method": HttpMethod.GET,
        "relative_path": path,
        "expected_status_codes": frozenset({200}),
        "rationale": "Exercises the endpoint.",
    }
    values.update(updates)
    return ApiTestCase.model_validate(values)


def _builder(
    host: str,
    addresses: tuple[str, ...],
    *,
    allow_private: bool = False,
    app_env: str = "production",
) -> SafeUrlBuilder:
    return SafeUrlBuilder(
        FakeResolver({host: addresses}),
        UrlSecurityPolicy(
            app_env=app_env,
            allow_private_networks=allow_private,
            allowed_target_hosts=frozenset({host}),
        ),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("base_url", "address"),
    [
        ("http://localhost", "127.0.0.1"),
        ("http://127.0.0.1", "127.0.0.1"),
        ("http://10.0.0.1", "10.0.0.1"),
        ("http://169.254.1.1", "169.254.1.1"),
        ("http://224.0.0.1", "224.0.0.1"),
        ("http://0.0.0.0", "0.0.0.0"),
        ("http://[::1]", "::1"),
        ("http://[::ffff:10.0.0.1]", "::ffff:10.0.0.1"),
    ],
)
async def test_blocks_local_private_and_special_addresses(base_url: str, address: str) -> None:
    host = base_url.split("//", 1)[1].strip("[]")
    builder = _builder(host, (address,))
    with pytest.raises(AppError) as error:
        await builder.build_and_validate(base_url, _case())
    assert error.value.code == "blocked_target_address"


@pytest.mark.asyncio
async def test_explicit_test_fixture_private_exception() -> None:
    builder = _builder("fixture.test", ("127.0.0.1",), allow_private=True, app_env="test")
    url = await builder.build_and_validate("http://fixture.test", _case())
    assert url == "http://fixture.test/pets"


@pytest.mark.asyncio
async def test_dns_name_resolving_to_private_address_is_blocked() -> None:
    builder = _builder("public-looking.test", ("192.168.1.5",))
    with pytest.raises(AppError) as error:
        await builder.build_and_validate("https://public-looking.test", _case())
    assert error.value.code == "blocked_target_address"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "base_url",
    [
        "http://user:password@safe.test",
        "ftp://safe.test",
        "http://bad_host.test",
        "http://safe.test/#fragment",
        "not-a-url",
    ],
)
async def test_rejects_malformed_or_credential_bearing_targets(base_url: str) -> None:
    builder = _builder("safe.test", ("93.184.216.34",))
    with pytest.raises(AppError):
        await builder.build_and_validate(base_url, _case())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "parameters"),
    [
        ("https://attacker.test/pets", {}),
        ("//attacker.test/pets", {}),
        ("/pets/../admin", {}),
        ("/pets/{pet_id}", {"pet_id": ".."}),
        ("/pets\\admin", {}),
    ],
)
async def test_rejects_unsafe_generated_paths(path: str, parameters: dict[str, object]) -> None:
    builder = _builder("safe.test", ("93.184.216.34",))
    case = _case("/placeholder").model_copy(
        update={"relative_path": path, "path_parameters": parameters}
    )
    with pytest.raises(AppError):
        await builder.build_and_validate("https://safe.test/api", case)


@pytest.mark.asyncio
async def test_final_url_stays_on_trusted_origin_and_encodes_parameters() -> None:
    builder = _builder("safe.test", ("93.184.216.34",))
    case = _case("/pets/{pet_id}", path_parameters={"pet_id": "pet 1"})
    url = await builder.build_and_validate("https://safe.test:8443/api", case)
    assert url == "https://safe.test:8443/api/pets/pet%201"


@pytest.mark.asyncio
async def test_redirects_are_rejected_and_cross_origin_is_distinguished() -> None:
    builder = _builder("safe.test", ("93.184.216.34",))
    with pytest.raises(AppError) as same_origin:
        await builder.validate_redirect("/health", "https://safe.test/pets")
    assert same_origin.value.code == "redirects_disabled"

    with pytest.raises(AppError) as cross_origin:
        await builder.validate_redirect("https://other.test/", "https://safe.test/pets")
    assert cross_origin.value.code == "redirect_origin_forbidden"


@pytest.mark.asyncio
async def test_redirect_to_blocked_literal_is_rejected() -> None:
    builder = _builder("safe.test", ("93.184.216.34",))
    with pytest.raises(AppError) as error:
        await builder.validate_redirect("http://127.0.0.1/private", "http://safe.test/pets")
    assert error.value.code == "redirect_origin_forbidden"
