"""Adaptation upgrade, tier 1: what generated tools may show, and the guards around reads.

Covers the column classification (``adaptation/exposure.py``), the compiler hiding secret and
unapproved personal columns, API replies trimmed to the declared schema, path parameters that
cannot walk the API's path, the own-database guard's query-string bypass and the discovery cut
that keeps whole tables.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from aura_core.adaptation.compiler import compile_blueprint
from aura_core.adaptation.exposure import Exposure, ExposurePolicy, classify
from aura_core.adaptation.planner import CapabilityRegistry, plan_capabilities
from aura_core.adaptation.runtime import project_to_schema
from aura_core.adapters.connectors.postgres import PostgresConnector
from aura_core.domain.ausm import ElementKind
from aura_core.domain.connectors import ConnectorDescriptor, ConnectorKind, IdentityMode
from aura_core.domain.errors import ValidationError
from aura_core.domain.templates import HttpGet, ReadTemplate, TemplateKind, render_http

BACKEND = Path(__file__).resolve().parents[2]


def _goldens():
    spec = importlib.util.spec_from_file_location("pilot_twin_goldens", BACKEND / "scripts" / "pilot_twin_goldens.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GOLDENS = _goldens()


class TestClassify:
    @pytest.mark.parametrize("name", [
        "password", "password_hash", "passwordHash", "api_key", "apiKey", "reset_token", "refresh_token",
        "ssn", "national_id", "card_number", "mfa_secret", "totp_seed", "private_key", "salt",
    ])
    def test_credentials_and_identity_numbers_are_secret(self, name: str) -> None:
        assert classify(name) is Exposure.SECRET

    @pytest.mark.parametrize("name", [
        "email", "contact_email", "phone", "mobile", "home_address", "zip", "date_of_birth", "dob",
        "salary", "iban", "latitude", "ip_address", "gender",
    ])
    def test_contact_money_and_location_are_personal(self, name: str) -> None:
        assert classify(name) is Exposure.PERSONAL

    def test_a_semantic_email_type_is_personal_whatever_the_name(self) -> None:
        assert classify("contact", "email") is Exposure.PERSONAL

    @pytest.mark.parametrize("name", ["id", "first_name", "last_name", "status", "total", "department_id",
                                      "created_at", "quantity", "description", "title"])
    def test_ordinary_columns_are_normal(self, name: str) -> None:
        assert classify(name) is Exposure.NORMAL


def _compiled(pilot: str, allow_personal=()):
    twin = GOLDENS.twin_for(pilot)
    plan = plan_capabilities(twin, CapabilityRegistry.from_directory())
    return compile_blueprint(twin, plan, connectors=GOLDENS.connector_refs(pilot), version=1,
                             allow_personal=allow_personal), twin


def _read_columns(blueprint) -> set[str]:
    names: set[str] = set()
    for template in blueprint.templates:
        sql = template.sql
        if sql is None:
            continue
        names.update(c.name for c in sql.columns)
        names.update(f.column for f in sql.filters + sql.any_of)
        names.update(a.column for a in sql.aggregates if a.column)
    return names


class TestCompilerHidesColumns:
    def test_personal_columns_are_hidden_and_listed_as_dropped(self) -> None:
        compiled, twin = _compiled("hr")
        read = _read_columns(compiled.blueprint)
        assert "email" not in read and "salary" not in read
        hidden = {d.key: d.reason for d in compiled.dropped if d.kind == "column"}
        assert hidden and set(hidden.values()) <= {"secret_column", "personal_column"}
        by_id = {e.id: e for e in twin.elements}
        assert {by_id[k].properties.get("identifier") for k in hidden} >= {"email", "salary"}

    def test_allowing_an_entity_shows_its_personal_columns(self) -> None:
        _, twin = _compiled("hr")
        employees = next(e.id for e in twin.of_kind(ElementKind.ENTITY)
                         if e.properties.get("identifier") == "employees")
        compiled, _ = _compiled("hr", allow_personal=[employees])
        assert {"email", "salary"} <= _read_columns(compiled.blueprint)
        assert any(t.id == "total_employees_salary" for t in compiled.blueprint.templates)

    def test_an_unknown_entity_in_allow_personal_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="allow_personal"):
            _compiled("hr", allow_personal=["hr-db:entity:nope"])

    def test_no_compiled_template_reads_a_secret_column(self) -> None:
        for pilot in ("hr", "ecommerce"):
            compiled, _ = _compiled(pilot)
            assert not [c for c in _read_columns(compiled.blueprint) if classify(c) is Exposure.SECRET]

    def test_the_policy_never_shows_a_secret_even_when_its_entity_is_allowed(self) -> None:
        _, twin = _compiled("hr")
        attribute = next(e for e in twin.of_kind(ElementKind.ATTRIBUTE))
        secret = attribute.__class__(**{**{f: getattr(attribute, f) for f in attribute.__dataclass_fields__},
                                        "properties": {**attribute.properties, "identifier": "password_hash"}})
        assert ExposurePolicy([secret.parent]).hidden_reason(secret) == "secret_column"


class TestReviewDataAccess:
    """GET /admin/blueprints/{version} ``data_access``: what the review screen lists per table."""

    def _employees(self, allow: bool):
        from aura_core.api.admin_adaptation import data_access

        _, twin = _compiled("hr")
        employees = next(e.id for e in twin.of_kind(ElementKind.ENTITY)
                         if e.properties.get("identifier") == "employees")
        compiled, twin = _compiled("hr", allow_personal=[employees] if allow else [])
        rows = data_access(compiled, twin)
        return next(r for r in rows if r["table"] == "employees"), employees

    def test_hidden_personal_columns_are_listed_and_none_shown(self) -> None:
        row, employees = self._employees(allow=False)
        assert row["entity"] == employees
        assert {"email", "salary"} <= set(row["personal"])
        assert row["personal_shown"] == []
        assert not {"email", "salary"} & set(row["shown"])

    def test_allowed_personal_columns_are_listed_as_allowed(self) -> None:
        row, _ = self._employees(allow=True)
        assert row["personal"] == []
        assert {"email", "salary"} <= set(row["personal_shown"])


class TestApiReplyTrimmed:
    SCHEMA = {"type": "array", "items": {"type": "object", "properties": {"id": {}, "order_id": {}}}}

    def test_undeclared_fields_are_dropped_and_api_spellings_kept(self) -> None:
        reply = [{"id": 1, "orderId": 7, "passwordHash": "x", "email": "a@b"}]
        assert project_to_schema(reply, self.SCHEMA) == [{"id": 1, "orderId": 7}]

    def test_a_single_record_and_a_schema_without_fields(self) -> None:
        one = {"type": "object", "properties": {"id": {}}}
        assert project_to_schema({"id": 1, "token": "t"}, one) == {"id": 1}
        assert project_to_schema({"a": 1}, {"type": "object"}) == {"a": 1}


class TestPathParameters:
    TEMPLATE = ReadTemplate("t", "api", TemplateKind.HTTP, http=HttpGet("/orders/{id}", path_params={"id": "id"}))

    @pytest.mark.parametrize("value", ["", ".", ".."])
    def test_dot_segments_and_empty_values_are_refused(self, value: str) -> None:
        with pytest.raises(ValidationError, match="path parameter"):
            render_http(self.TEMPLATE, {"id": value})

    def test_ordinary_values_are_encoded(self) -> None:
        assert render_http(self.TEMPLATE, {"id": "a/../b"}).startswith("/orders/a%2F..%2Fb")


def _pg(endpoint: str) -> PostgresConnector:
    descriptor = ConnectorDescriptor(id="db", kind=ConnectorKind.POSTGRES, identity_mode=IdentityMode.SERVICE_ACCOUNT,
                                     display_name="DB", endpoint=endpoint, options={"user": "reader"})
    return PostgresConnector(descriptor, None, forbidden=frozenset({("aura.internal", 5432, "aura")}))


class TestOwnDatabaseGuard:
    @pytest.mark.parametrize("endpoint", [
        "postgresql:///?host=aura.internal&dbname=aura",
        "postgresql://other.example.com/x?host=aura.internal",
        "postgresql://other.example.com/x?dbname=aura&port=5432",
        "postgresql://other.example.com/x?hostaddr=10.0.0.5",
    ])
    def test_query_string_addresses_are_refused(self, endpoint: str) -> None:
        assert _pg(endpoint)._preflight() == "invalid_endpoint"

    def test_the_own_database_is_refused_and_another_is_not(self) -> None:
        assert _pg("postgresql://aura.internal:5432/aura")._preflight() == "own_database"
        assert _pg("postgresql://other.example.com/x")._preflight() is None


# ------------------------------------------------------------------------------- tier 2: a stable twin


def _with_stats(twin, **stats):
    import dataclasses

    elements = tuple(
        dataclasses.replace(e, properties={**e.properties, **stats}) if e.kind is ElementKind.ATTRIBUTE else e
        for e in twin.elements
    )
    return dataclasses.replace(twin, elements=elements)


class TestStableTwin:
    def test_statistics_do_not_change_the_structure_digest(self) -> None:
        from aura_core.adaptation.twin import structural_diff, structure_digest

        twin = GOLDENS.twin_for("hr")
        moved = _with_stats(twin, null_ratio=0.5, distinct_ratio=0.25, sampled_rows=77)
        assert moved.digest != twin.digest
        assert structure_digest(moved) == structure_digest(twin)
        diff = structural_diff(twin, moved)
        assert not diff.added and not diff.removed and not diff.changed

    def test_a_new_column_changes_the_structure(self) -> None:
        from aura_core.adaptation.twin import structural_diff, structure_digest

        base = GOLDENS.twin_for("hr")
        changed = GOLDENS.twin_for("hr", version=2, cat=GOLDENS.CHANGES["add"](GOLDENS.catalog("hr")))
        assert structure_digest(changed) != structure_digest(base)
        assert structural_diff(base, changed).added

    def test_renames_over_too_many_pairs_are_not_guessed(self) -> None:
        from aura_core.adaptation import twin as twin_module

        old = [object()] * 600
        new = [object()] * 600
        assert twin_module._pair(old, new, lambda a, b: 1.0) == []
