"""ADR-074 section 4: the library's limits are the approved figures and can be changed by environment."""

from __future__ import annotations

import pytest

from aura_core.config import load_settings
from aura_core.domain.errors import ConfigurationError
from aura_core.domain.generated_documents import DocumentLimits

_ENV = (
    "AURA_GENERATED_DOCUMENTS_MAX_DOCUMENT_BYTES",
    "AURA_GENERATED_DOCUMENTS_MAX_DOCUMENTS",
    "AURA_GENERATED_DOCUMENTS_MAX_TOTAL_BYTES",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in _ENV:
        monkeypatch.delenv(name, raising=False)


def test_the_defaults_are_the_figures_the_owner_approved() -> None:
    """10 MB per document, 200 MB per person (approved 2026-12-10); 1,000 documents since ADR-084,
    where the plan's storage is the real limit."""
    settings = load_settings(refresh=True, validate=False).generated_documents
    assert (settings.max_document_bytes, settings.max_documents, settings.max_total_bytes) == (
        10_000_000, 1000, 200_000_000)


def test_limits_are_what_the_store_is_given() -> None:
    limits = load_settings(refresh=True, validate=False).generated_documents.limits()
    assert limits == DocumentLimits(max_document_bytes=10_000_000, max_documents=1000, max_total_bytes=200_000_000)


def test_each_limit_can_be_changed_by_environment(monkeypatch) -> None:
    monkeypatch.setenv("AURA_GENERATED_DOCUMENTS_MAX_DOCUMENT_BYTES", "5000000")
    monkeypatch.setenv("AURA_GENERATED_DOCUMENTS_MAX_DOCUMENTS", "25")
    monkeypatch.setenv("AURA_GENERATED_DOCUMENTS_MAX_TOTAL_BYTES", "50000000")
    settings = load_settings(refresh=True, validate=False).generated_documents
    assert (settings.max_document_bytes, settings.max_documents, settings.max_total_bytes) == (
        5_000_000, 25, 50_000_000)


@pytest.mark.parametrize("name,value", [
    ("AURA_GENERATED_DOCUMENTS_MAX_DOCUMENT_BYTES", "0"),
    ("AURA_GENERATED_DOCUMENTS_MAX_DOCUMENTS", "0"),
    ("AURA_GENERATED_DOCUMENTS_MAX_TOTAL_BYTES", "-5"),
    ("AURA_GENERATED_DOCUMENTS_MAX_DOCUMENTS", "999999999"),
])
def test_a_limit_outside_its_bounds_is_refused_not_silently_clamped(monkeypatch, name, value) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError):
        load_settings(refresh=True, validate=False)


def test_one_document_may_not_be_allowed_to_exceed_the_whole_library(monkeypatch) -> None:
    monkeypatch.setenv("AURA_GENERATED_DOCUMENTS_MAX_DOCUMENT_BYTES", "20000000")
    monkeypatch.setenv("AURA_GENERATED_DOCUMENTS_MAX_TOTAL_BYTES", "10000000")
    settings = load_settings(refresh=True, validate=False)
    with pytest.raises(ConfigurationError) as refused:
        settings.validate()
    assert any("MAX_DOCUMENT_BYTES must be <=" in p for p in refused.value.details["problems"])
