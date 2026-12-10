"""A one-line-per-operation summary of the v3 HTTP contract (architecture evaluation 2026-12-10, R8).

The Flutter client, the console and the desktop daemon hand-write every request and response
shape. Nothing told a reviewer that a change to ``aura_core/api`` changed what those clients
receive. ``docs/schemas/api-v3-operations.txt`` is that signal: one sorted line per operation
(method, path, query parameters, request body, success response), checked by
``tests/unit/test_api_contract_snapshot.py`` and rewritten by the same test run with
``AURA_UPDATE_API_CONTRACT=1``.

A line rather than the full OpenAPI document (about 260 KB): a contract change shows up as a
one-line diff, and two PRs that touch different routes merge without conflict.

A success response with no schema is written as ``untyped``. Those are routes that return a bare
``JSONResponse`` dict, so no client can generate a type from them. The snapshot test keeps their
number from growing.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

__all__ = ["contract_lines", "untyped_operations"]

_METHODS = ("get", "post", "put", "patch", "delete")


def _ref_name(schema: Mapping[str, Any] | None) -> str:
    """A schema as a short, stable token: its component name, a list of one, or its kind."""
    if not schema:
        return "untyped"
    if "$ref" in schema:
        return str(schema["$ref"]).rsplit("/", 1)[-1]
    if schema.get("type") == "array":
        return f"list[{_ref_name(schema.get('items'))}]"
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return "|".join(sorted(_ref_name(s) for s in schema[key]))
    return str(schema.get("type") or "object")


def _operations(spec: Mapping[str, Any]) -> Iterable[tuple[str, str, Mapping[str, Any]]]:
    for path, item in (spec.get("paths") or {}).items():
        for method in _METHODS:
            if method in item:
                yield method.upper(), path, item[method]


def _success(operation: Mapping[str, Any]) -> str:
    responses = operation.get("responses") or {}
    for code in sorted(c for c in responses if str(c).startswith("2")):
        content = responses[code].get("content")
        if not content:
            return f"{code}=empty"
        if "text/event-stream" in content and "application/json" not in content:
            return f"{code}=stream"
        media = content.get("application/json") or next(iter(content.values()), {})
        return f"{code}={_ref_name(media.get('schema'))}"
    return "none"


def _body(operation: Mapping[str, Any]) -> str:
    content = ((operation.get("requestBody") or {}).get("content") or {})
    if not content:
        return "-"
    media = content.get("application/json") or next(iter(content.values()), {})
    return _ref_name(media.get("schema"))


def _query(operation: Mapping[str, Any]) -> str:
    names = sorted(p["name"] for p in operation.get("parameters") or () if p.get("in") == "query")
    return ",".join(names) or "-"


def contract_lines(spec: Mapping[str, Any]) -> list[str]:
    """``METHOD path  query=a,b  body=Model  ok=200=Model``, one per operation, sorted."""
    return sorted(
        f"{method} {path}  query={_query(op)}  body={_body(op)}  ok={_success(op)}"
        for method, path, op in _operations(spec)
    )


def untyped_operations(spec: Mapping[str, Any]) -> list[str]:
    """``METHOD path`` of every operation whose success response declares no schema."""
    return sorted(
        f"{method} {path}" for method, path, op in _operations(spec) if _success(op).endswith("=untyped")
    )
