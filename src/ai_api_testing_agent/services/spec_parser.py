"""Deterministic, local-only OpenAPI parsing and normalization."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, Literal, cast

import yaml
from pydantic import ValidationError
from yaml import YAMLError

from ai_api_testing_agent.config.settings import Settings
from ai_api_testing_agent.domain.errors import AppError
from ai_api_testing_agent.domain.models.http import (
    ApiOperation,
    HttpMethod,
    OpenApiParameter,
    OpenApiRequestBody,
    OpenApiResponse,
)
from ai_api_testing_agent.domain.models.openapi import OpenApiInfo, SpecificationInspection

type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]

_VERSION_PATTERN = re.compile(r"^3\.(?:0|1)\.\d+$")
_PATH_ITEM_FIELDS = {
    "$ref",
    "summary",
    "description",
    "get",
    "put",
    "post",
    "delete",
    "options",
    "head",
    "patch",
    "trace",
    "servers",
    "parameters",
}
_OPERATION_METHODS = {
    "get": HttpMethod.GET,
    "put": HttpMethod.PUT,
    "post": HttpMethod.POST,
    "delete": HttpMethod.DELETE,
    "options": HttpMethod.OPTIONS,
    "head": HttpMethod.HEAD,
    "patch": HttpMethod.PATCH,
    "trace": HttpMethod.TRACE,
}
_CONTENT_TYPES = {
    "json": {"application/json", "application/openapi+json"},
    "yaml": {"application/yaml", "application/x-yaml", "text/yaml", "text/x-yaml"},
}


@dataclass(frozen=True, slots=True)
class UploadedSpecification:
    """Bounded upload content passed from the HTTP boundary."""

    filename: str
    content_type: str | None
    content: bytes


class LocalReferenceResolver:
    """Resolve JSON Pointer references without filesystem or network access."""

    def __init__(self, document: JsonObject, max_depth: int, max_nodes: int) -> None:
        self._document = document
        self._max_depth = max_depth
        self._max_nodes = max_nodes
        self._expanded_nodes = 0

    def resolve(self) -> JsonObject:
        resolved = self._resolve_value(self._document, depth=0, reference_stack=())
        if not isinstance(resolved, dict):
            raise _invalid_spec()
        return resolved

    def _resolve_value(
        self, value: JsonValue, depth: int, reference_stack: tuple[str, ...]
    ) -> JsonValue:
        self._count_node()
        if isinstance(value, list):
            return [self._resolve_value(item, depth, reference_stack) for item in value]
        if not isinstance(value, dict):
            return value

        reference = value.get("$ref")
        if reference is not None:
            if not isinstance(reference, str):
                raise _invalid_spec("A $ref value must be a string.")
            if not reference.startswith("#/"):
                raise AppError(
                    code="external_reference_forbidden",
                    safe_message="Only local OpenAPI references are allowed.",
                )
            if depth >= self._max_depth:
                raise AppError(
                    code="reference_depth_exceeded",
                    safe_message="The OpenAPI reference depth limit was exceeded.",
                )
            if reference in reference_stack:
                raise AppError(
                    code="circular_reference",
                    safe_message="The OpenAPI document contains a circular reference.",
                )
            target = self._lookup_pointer(reference)
            resolved_target = self._resolve_value(
                deepcopy(target), depth + 1, (*reference_stack, reference)
            )
            if not isinstance(resolved_target, dict):
                if len(value) != 1:
                    raise _invalid_spec("A referenced scalar cannot have sibling fields.")
                return resolved_target
            siblings = {key: item for key, item in value.items() if key != "$ref"}
            resolved_siblings = self._resolve_value(siblings, depth, reference_stack)
            if not isinstance(resolved_siblings, dict):
                raise _invalid_spec()
            return {**resolved_target, **resolved_siblings}

        return {
            key: self._resolve_value(item, depth, reference_stack) for key, item in value.items()
        }

    def _lookup_pointer(self, reference: str) -> JsonValue:
        current: JsonValue = self._document
        for raw_token in reference[2:].split("/"):
            token = raw_token.replace("~1", "/").replace("~0", "~")
            if isinstance(current, dict):
                if token not in current:
                    raise _invalid_spec("A local reference target does not exist.")
                current = current[token]
            elif isinstance(current, list):
                try:
                    current = current[int(token)]
                except (ValueError, IndexError) as exc:
                    raise _invalid_spec("A local reference target does not exist.") from exc
            else:
                raise _invalid_spec("A local reference target does not exist.")
        return current

    def _count_node(self) -> None:
        self._expanded_nodes += 1
        if self._expanded_nodes > self._max_nodes:
            raise AppError(
                code="document_too_complex",
                safe_message="The OpenAPI document exceeds the complexity limit.",
            )


class OpenApiInspector:
    """Parse, validate, resolve, and normalize one OpenAPI upload."""

    def __init__(self, settings: Settings) -> None:
        self._max_file_bytes = settings.max_openapi_file_bytes
        self._max_ref_depth = settings.max_openapi_ref_depth
        self._max_nodes = settings.max_openapi_document_nodes
        self._max_operations = settings.max_endpoints_per_spec

    @property
    def max_file_bytes(self) -> int:
        return self._max_file_bytes

    def inspect(self, upload: UploadedSpecification) -> SpecificationInspection:
        document_format = self._validate_file_type(upload.filename, upload.content_type)
        document = self._parse(upload.content, document_format)
        self._validate_structure(document)
        self._count_document_nodes(document)
        resolved = LocalReferenceResolver(
            document, max_depth=self._max_ref_depth, max_nodes=self._max_nodes
        ).resolve()
        operations = self._normalize_operations(resolved)
        info_value = cast(dict[str, JsonValue], resolved["info"])
        return SpecificationInspection(
            openapi_version=cast(str, resolved["openapi"]),
            format=document_format,
            info=OpenApiInfo(
                title=cast(str, info_value["title"]),
                version=cast(str, info_value["version"]),
                description=_optional_string(info_value.get("description"), "info.description"),
            ),
            operation_count=len(operations),
            operations=tuple(operations),
        )

    def _validate_file_type(
        self, filename: str, content_type: str | None
    ) -> Literal["json", "yaml"]:
        suffix = PurePath(filename).suffix.lower()
        document_format: Literal["json", "yaml"]
        if suffix == ".json":
            document_format = "json"
        elif suffix in {".yaml", ".yml"}:
            document_format = "yaml"
        else:
            raise AppError(
                code="unsupported_file_type",
                safe_message="Only OpenAPI JSON and YAML files are supported.",
                status_code=415,
            )
        normalized_type = (content_type or "").partition(";")[0].strip().lower()
        if normalized_type not in _CONTENT_TYPES[document_format]:
            raise AppError(
                code="unsupported_file_type",
                safe_message="The upload content type does not match its file extension.",
                status_code=415,
            )
        return document_format

    def _parse(self, content: bytes, document_format: Literal["json", "yaml"]) -> JsonObject:
        if not content:
            raise AppError(code="empty_file", safe_message="The uploaded file is empty.")
        if len(content) > self._max_file_bytes:
            raise AppError(
                code="file_too_large",
                safe_message="The uploaded file exceeds the configured size limit.",
                status_code=413,
            )
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _invalid_spec("The uploaded file must be UTF-8 encoded.") from exc
        try:
            parsed: object = json.loads(text) if document_format == "json" else yaml.safe_load(text)
        except (json.JSONDecodeError, YAMLError) as exc:
            raise _invalid_spec("The uploaded OpenAPI document is malformed.") from exc
        if not isinstance(parsed, dict):
            raise _invalid_spec("The OpenAPI document root must be an object.")
        if not all(isinstance(key, str) for key in parsed):
            raise _invalid_spec("OpenAPI object keys must be strings.")
        return cast(JsonObject, parsed)

    def _validate_structure(self, document: JsonObject) -> None:
        version = document.get("openapi")
        if not isinstance(version, str) or not _VERSION_PATTERN.fullmatch(version):
            raise AppError(
                code="unsupported_openapi_version",
                safe_message="Only OpenAPI 3.0.x and 3.1.x documents are supported.",
            )
        info = document.get("info")
        if not isinstance(info, dict):
            raise _invalid_spec("The OpenAPI info object is required.")
        if not isinstance(info.get("title"), str) or not info["title"]:
            raise _invalid_spec("OpenAPI info.title must be a non-empty string.")
        if not isinstance(info.get("version"), str) or not info["version"]:
            raise _invalid_spec("OpenAPI info.version must be a non-empty string.")
        paths = document.get("paths")
        if not isinstance(paths, dict):
            raise _invalid_spec("The OpenAPI paths object is required.")
        for path, path_item in paths.items():
            if not isinstance(path, str) or not path.startswith("/") or path.startswith("//"):
                raise _invalid_spec("Each OpenAPI path must begin with one slash.")
            if not isinstance(path_item, dict):
                raise _invalid_spec("Each OpenAPI path item must be an object.")
            for field, value in path_item.items():
                if not isinstance(field, str):
                    raise _invalid_spec("Path item field names must be strings.")
                if field not in _PATH_ITEM_FIELDS and not field.startswith("x-"):
                    raise _invalid_spec("A path item contains an unsupported field or HTTP method.")
                if field in _OPERATION_METHODS and not isinstance(value, dict):
                    raise _invalid_spec("Each OpenAPI operation must be an object.")

    def _count_document_nodes(self, document: JsonObject) -> None:
        count = 0
        stack: list[JsonValue] = [document]
        while stack:
            value = stack.pop()
            count += 1
            if count > self._max_nodes:
                raise AppError(
                    code="document_too_complex",
                    safe_message="The OpenAPI document exceeds the complexity limit.",
                )
            if isinstance(value, dict):
                if not all(isinstance(key, str) for key in value):
                    raise _invalid_spec("OpenAPI object keys must be strings.")
                stack.extend(value.values())
            elif isinstance(value, list):
                stack.extend(value)
            elif not isinstance(value, str | int | float | bool) and value is not None:
                raise _invalid_spec("The OpenAPI document contains an unsupported value type.")

    def _normalize_operations(self, document: JsonObject) -> list[ApiOperation]:
        paths = cast(dict[str, JsonValue], document["paths"])
        normalized: list[ApiOperation] = []
        for path, path_item_value in paths.items():
            path_item = _require_mapping(path_item_value, "path item")
            path_parameters = self._normalize_parameters(path_item.get("parameters", []))
            for method_name, method in _OPERATION_METHODS.items():
                operation_value = path_item.get(method_name)
                if operation_value is None:
                    continue
                operation = _require_mapping(operation_value, "operation")
                own_parameters = self._normalize_parameters(operation.get("parameters", []))
                parameters = _merge_parameters(path_parameters, own_parameters)
                try:
                    normalized.append(
                        ApiOperation(
                            operation_id=_optional_string(
                                operation.get("operationId"), "operationId"
                            ),
                            method=method,
                            path=path,
                            summary=_optional_string(operation.get("summary"), "summary"),
                            description=_optional_string(
                                operation.get("description"), "description"
                            ),
                            parameters=parameters,
                            request_body=self._normalize_request_body(operation.get("requestBody")),
                            responses=self._normalize_responses(operation.get("responses")),
                            security=self._normalize_security(
                                operation.get("security")
                                if "security" in operation
                                else document.get("security")
                            ),
                        )
                    )
                except ValidationError as exc:
                    raise _invalid_spec("An OpenAPI operation contains invalid values.") from exc
                if len(normalized) > self._max_operations:
                    raise AppError(
                        code="too_many_operations",
                        safe_message="The OpenAPI document contains too many operations.",
                    )
        return normalized

    def _normalize_parameters(self, value: JsonValue) -> tuple[OpenApiParameter, ...]:
        if not isinstance(value, list):
            raise _invalid_spec("Operation parameters must be an array.")
        parameters: list[OpenApiParameter] = []
        for item in value:
            parameter = _require_mapping(item, "parameter")
            try:
                parameters.append(
                    OpenApiParameter.model_validate(
                        {
                            "name": parameter.get("name"),
                            "in": parameter.get("in"),
                            "required": parameter.get("required"),
                            "description": parameter.get("description"),
                            "schema": _optional_schema(parameter.get("schema")),
                        }
                    )
                )
            except ValidationError as exc:
                raise _invalid_spec("An OpenAPI parameter is invalid.") from exc
        return tuple(parameters)

    def _normalize_request_body(self, value: JsonValue | None) -> OpenApiRequestBody | None:
        if value is None:
            return None
        body = _require_mapping(value, "request body")
        try:
            return OpenApiRequestBody(
                required=_optional_bool(body.get("required"), "requestBody.required"),
                description=_optional_string(body.get("description"), "requestBody.description"),
                content=_normalize_content(body.get("content", {})),
            )
        except ValidationError as exc:
            raise _invalid_spec("The OpenAPI request body is invalid.") from exc

    def _normalize_responses(self, value: JsonValue | None) -> tuple[OpenApiResponse, ...]:
        if value is None:
            raise _invalid_spec("Each OpenAPI operation requires a responses object.")
        responses = _require_mapping(value, "responses")
        if not responses:
            raise _invalid_spec("Each OpenAPI operation requires at least one response.")
        normalized: list[OpenApiResponse] = []
        for status_code, response_value in responses.items():
            response = _require_mapping(response_value, "response")
            try:
                normalized.append(
                    OpenApiResponse(
                        status_code=status_code,
                        description=_optional_string(
                            response.get("description"), "response.description"
                        ),
                        content=_normalize_content(response.get("content", {})),
                    )
                )
            except ValidationError as exc:
                raise _invalid_spec("An OpenAPI response is invalid.") from exc
        return tuple(normalized)

    def _normalize_security(
        self, value: JsonValue | None
    ) -> tuple[dict[str, tuple[str, ...]], ...] | None:
        if value is None:
            return None
        if not isinstance(value, list):
            raise _invalid_spec("Operation security must be an array.")
        requirements: list[dict[str, tuple[str, ...]]] = []
        for item in value:
            requirement = _require_mapping(item, "security requirement")
            normalized: dict[str, tuple[str, ...]] = {}
            for scheme, scopes_value in requirement.items():
                if not isinstance(scopes_value, list) or not all(
                    isinstance(scope, str) for scope in scopes_value
                ):
                    raise _invalid_spec("Security requirement scopes must be strings.")
                normalized[scheme] = tuple(cast(list[str], scopes_value))
            requirements.append(normalized)
        return tuple(requirements)


def _require_mapping(value: JsonValue, name: str) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise _invalid_spec(f"The OpenAPI {name} must be an object.")
    return value


def _optional_string(value: JsonValue | None, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _invalid_spec(f"OpenAPI {name} must be a string.")
    return value


def _optional_bool(value: JsonValue | None, name: str) -> bool | None:
    if value is None:
        return None
    if not isinstance(value, bool):
        raise _invalid_spec(f"OpenAPI {name} must be a boolean.")
    return value


def _optional_schema(value: JsonValue | None) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _invalid_spec("An OpenAPI schema must be an object.")
    return cast(dict[str, Any], value)


def _normalize_content(value: JsonValue) -> dict[str, dict[str, Any] | None]:
    content = _require_mapping(value, "content")
    normalized: dict[str, dict[str, Any] | None] = {}
    for media_type, media_value in content.items():
        media = _require_mapping(media_value, "media type")
        normalized[media_type] = _optional_schema(media.get("schema"))
    return normalized


def _merge_parameters(
    inherited: tuple[OpenApiParameter, ...], own: tuple[OpenApiParameter, ...]
) -> tuple[OpenApiParameter, ...]:
    merged = {(item.name, item.location): item for item in inherited}
    merged.update({(item.name, item.location): item for item in own})
    return tuple(merged.values())


def _invalid_spec(message: str = "The uploaded OpenAPI document is invalid.") -> AppError:
    return AppError(code="invalid_openapi", safe_message=message)
