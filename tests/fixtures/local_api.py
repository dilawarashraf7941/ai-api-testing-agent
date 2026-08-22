"""Deterministic in-process API fixture; production code never imports this module."""

import asyncio

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, RedirectResponse, Response

fixture_app = FastAPI()


@fixture_app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@fixture_app.get("/pets")
async def list_pets() -> dict[str, list[dict[str, str]]]:
    return {"items": [{"id": "pet-1", "name": "Ada"}]}


@fixture_app.head("/pets")
async def head_pets() -> Response:
    return Response(status_code=200)


@fixture_app.options("/pets")
async def options_pets() -> Response:
    return Response(status_code=204, headers={"Allow": "GET,HEAD,OPTIONS"})


@fixture_app.get("/pets/{pet_id}", response_model=None)
async def get_pet(pet_id: str) -> dict[str, str] | Response:
    if pet_id == "missing":
        return Response(status_code=404)
    return {"id": pet_id, "name": "Ada"}


@fixture_app.get("/delay")
async def delayed() -> dict[str, str]:
    await asyncio.sleep(0.1)
    return {"status": "late"}


@fixture_app.get("/malformed-json")
async def malformed_json() -> PlainTextResponse:
    return PlainTextResponse("{not-json", media_type="application/json")


@fixture_app.get("/oversized")
async def oversized() -> PlainTextResponse:
    return PlainTextResponse("x" * 4096)


@fixture_app.get("/redirect-local")
async def redirect_local() -> RedirectResponse:
    return RedirectResponse("/health", status_code=302)


@fixture_app.get("/redirect-external")
async def redirect_external() -> RedirectResponse:
    return RedirectResponse("https://example.invalid/", status_code=302)


@fixture_app.get("/redirect-blocked")
async def redirect_blocked() -> RedirectResponse:
    return RedirectResponse("http://127.0.0.1/private", status_code=302)


@fixture_app.get("/sensitive-headers")
async def sensitive_headers() -> Response:
    return Response(
        content="ok",
        headers={"Set-Cookie": "session=secret", "X-Visible": "safe"},
    )


@fixture_app.get("/failure")
async def failure() -> None:
    raise RuntimeError("fixture-internal-detail")
