"""Who gets the Engineer: Developer, Admin and SuperAdmin (decision D-04).

``capabilities_for_role`` matches roles exactly -- ``Admin`` does not imply ``SuperAdmin``, and neither
implies ``Developer`` -- so the deployment's ``AURA_ENGINEER_AGENT_ROLES`` must name all three. It
defaults empty in code (a deliberate, per-deployment grant), which makes the *shipped* values the
thing to keep right: ``vps-update.sh`` used to write only ``Admin,SuperAdmin``, leaving every
Developer without the Engineer on a fresh host. These tests pin the rule and the shipped values.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from aura_core.config.settings import SecuritySettings
from aura_core.security.role_capabilities import ENGINEER_AGENT, capabilities_for_role

_DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
_DECIDED = ("Developer", "Admin", "SuperAdmin")


def _settings(*roles: str) -> SecuritySettings:
    return SecuritySettings(engineer_agent_roles=tuple(roles))


@pytest.mark.parametrize("role", _DECIDED)
def test_every_decided_role_gets_the_engineer(role: str) -> None:
    assert ENGINEER_AGENT in capabilities_for_role(_settings(*_DECIDED), role)


def test_an_ordinary_user_does_not_get_it() -> None:
    assert capabilities_for_role(_settings(*_DECIDED), "User") == ()


@pytest.mark.parametrize("missing", _DECIDED)
def test_a_role_left_out_of_the_list_is_refused(missing: str) -> None:
    # Exact matching: leaving one out locks that role out, whatever the others hold.
    kept = [r for r in _DECIDED if r != missing]
    assert ENGINEER_AGENT not in capabilities_for_role(_settings(*kept), missing)


def test_the_code_default_grants_nobody() -> None:
    # Deny by default stays: the persona can run commands and push code, so an operator opts roles in.
    for role in (*_DECIDED, "User"):
        assert ENGINEER_AGENT not in capabilities_for_role(SecuritySettings(), role)


def test_admin_rights_do_not_by_themselves_grant_the_engineer() -> None:
    caps = capabilities_for_role(_settings("Developer"), "Admin")
    assert "admin.act" in caps
    assert ENGINEER_AGENT not in caps


def test_vps_update_writes_all_three_roles_on_a_fresh_host() -> None:
    script = (_DEPLOY / "scripts" / "vps-update.sh").read_text()
    assert 'set_env_value AURA_ENGINEER_AGENT_ROLES "Developer,Admin,SuperAdmin"' in script
    assert 'set_env_value AURA_ENGINEER_AGENT_ROLES "Admin,SuperAdmin"' not in script


def test_vps_update_names_a_decided_role_an_existing_value_leaves_out() -> None:
    script = (_DEPLOY / "scripts" / "vps-update.sh").read_text()
    assert "for role in Developer Admin SuperAdmin; do" in script
    assert "cannot use the Engineer" in script
    # An existing value is somebody's choice: it is reported, never rewritten.
    assert "(already configured, left alone)" in script


def test_the_example_env_documents_the_decided_roles() -> None:
    example = (_DEPLOY / ".env.example").read_text()
    assert "AURA_ENGINEER_AGENT_ROLES=Developer,Admin,SuperAdmin" in example
