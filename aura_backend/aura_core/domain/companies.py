"""Companies: the named projects one install serves (ADR-019 amended, Track AP).

A company is a blueprint project with a URL name. Everything Track AP keeps per project -- its
connectors, twin, blueprints, drift findings, jobs and approvals -- is keyed by the company's
``id``, which is also the name in ``/api/v3/blueprint/<company>/...``.

Access is a member list, not a platform role. A company attached to a team workspace (ADR-094) takes
that team's people and roles as the list; one that is not attached keeps its own list of *verified*
emails. Either way membership grants the company's capability (:func:`company_capability`) on that company's
routes only; nothing else grants it, so a member of one company reaches no other (and a customer
signed in on the web, whose platform role is capped at ``User``, can still be a member).

Stdlib only (ADR-001).
"""

from __future__ import annotations

import base64
import enum
import hashlib
import re
from dataclasses import dataclass
from typing import Final

from .ausm import PROJECT_ID_PATTERN
from .errors import ValidationError
from .tenancy import WorkspaceRole, is_workspace_id

__all__ = [
    "LEGACY_PROJECT_ID",
    "AccessChange",
    "AccessPerson",
    "Company",
    "CompanyMember",
    "CompanyState",
    "TeamAccess",
    "normalize_email",
    "company_tag",
    "company_capability",
    "is_company_capability",
    "company_role_prefix",
    "company_selection_prefix",
    "validate_company_id",
]

#: The project every install had before companies existed (ADR-019). It keeps its old names -- tool
#: names ``bp<version>_*``, agent ids ``bp_*``, capability ``project_data`` -- so a blueprint that
#: was approved under them means what it meant when it was approved.
LEGACY_PROJECT_ID: Final = "p0"

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}\.[^@\s]{2,}$")
_RESERVED = frozenset({"admin", "companies", "members", "chat", "health", "me", "api"})


class CompanyState(str, enum.Enum):
    #: Serving: its members may use the company routes.
    ACTIVE = "active"
    #: Switched off by a Super Admin: the company routes answer 404. Nothing is deleted.
    DISABLED = "disabled"
    #: The pre-companies project (``p0``): serves as before, under its old names.
    LEGACY = "legacy"

    def __str__(self) -> str:
        return self.value

    @property
    def serves(self) -> bool:
        return self is not CompanyState.DISABLED


class TeamAccess(str, enum.Enum):
    """Who in the attached team may use the company's agents and tools (ADR-094)."""

    #: The team's Owner and Admins. What a company is attached with unless the operator says otherwise.
    ADMINS = "admins"
    #: Every member of the team.
    EVERYONE = "everyone"

    def __str__(self) -> str:
        return self.value

    def allows(self, role: WorkspaceRole) -> bool:
        return self is TeamAccess.EVERYONE or role in (WorkspaceRole.OWNER, WorkspaceRole.ADMIN)


def validate_company_id(company_id: str) -> str:
    """The company id (and URL name), or :class:`ValidationError`."""
    if not isinstance(company_id, str) or not PROJECT_ID_PATTERN.match(company_id):
        raise ValidationError(
            "a company name is 1-32 characters: a lower-case letter, then letters, digits, - or _",
            details={"field": "company"},
        )
    if company_id in _RESERVED:
        raise ValidationError("that company name is reserved", details={"field": "company"})
    return company_id


def normalize_email(email: str) -> str:
    """The form a member is stored and matched by: trimmed and lower-cased."""
    value = (email or "").strip().lower()
    if len(value) > 254 or not _EMAIL.match(value):
        raise ValidationError("a member is a valid email address", details={"field": "email"})
    return value


def company_tag(company_id: str) -> str:
    """A short snake_case code unique to the company, used inside registered tool and agent names.

    Providers cap function names at 64 characters and a blueprint tool name is up to 48, so the
    whole company id (up to 32) cannot go in. Derived, never stored: a stored field would change
    the blueprint digest. ``""`` for the legacy project, which keeps its old names. Uniqueness is
    checked when a company is created."""
    if company_id == LEGACY_PROJECT_ID:
        return ""
    digest = hashlib.sha256(company_id.encode("utf-8")).digest()
    return base64.b32encode(digest[:5]).decode("ascii").lower()[:6]


def company_capability(company_id: str) -> str:
    """The capability that opens one company's generated agents and tools."""
    return "project_data" if company_id == LEGACY_PROJECT_ID else f"project:{company_id}"


def is_company_capability(capability: str) -> bool:
    """Whether ``capability`` belongs to a named company (not the legacy project): held on that
    company's own routes only, so nothing that serves everybody may offer what needs it."""
    return capability.startswith("project:")


def company_selection_prefix(company_id: str) -> str:
    """Prefix of the role-governed capability selections (``project_data:<key>`` for legacy)."""
    return "project_data:" if company_id == LEGACY_PROJECT_ID else f"project:{company_id}:"


def company_role_prefix(company_id: str) -> str:
    """Prefix of a caller's binding to one source-system role (``project_role:<role>`` for legacy).

    ``@`` rather than ``:`` after the company because a role id itself contains colons
    (``velvet-db:role:aura_ro``), so ``project_role:<company>:<role>`` could be read as a legacy
    role of that name."""
    return "project_role:" if company_id == LEGACY_PROJECT_ID else f"project_role@{company_id}:"


@dataclass(frozen=True, slots=True)
class Company:
    id: str
    name: str
    state: CompanyState
    created_by: str
    created_at: str  # ISO-8601 UTC
    #: The team workspace this company belongs to (ADR-094), or ``None`` while it keeps its own
    #: email list. An id whose team is gone opens the company to nobody: it never falls back to the list.
    workspace_id: str | None = None
    team_access: TeamAccess = TeamAccess.ADMINS

    def __post_init__(self) -> None:
        if self.id != LEGACY_PROJECT_ID:
            validate_company_id(self.id)
        if self.workspace_id is not None:
            if self.id == LEGACY_PROJECT_ID:
                raise ValidationError("the original connected system cannot belong to a team")
            if not is_workspace_id(self.workspace_id):
                raise ValidationError("a workspace id is 32 lowercase hex characters", details={"field": "workspace_id"})
        if not self.name.strip() or len(self.name) > 120:
            raise ValidationError("a company name is 1-120 characters", details={"field": "name"})
        if not self.created_by.strip() or len(self.created_by) > 256:
            raise ValidationError("created_by must be 1-256 characters")

    @property
    def tag(self) -> str:
        return company_tag(self.id)

    @property
    def capability(self) -> str:
        return company_capability(self.id)

    @property
    def serves(self) -> bool:
        return self.state.serves


@dataclass(frozen=True, slots=True)
class CompanyMember:
    company_id: str
    email: str
    added_by: str
    added_at: str  # ISO-8601 UTC

    def __post_init__(self) -> None:
        if self.email != normalize_email(self.email):
            raise ValidationError("a member's email is stored lower-cased", details={"field": "email"})


@dataclass(frozen=True, slots=True)
class AccessPerson:
    """One person in an :class:`AccessChange`. ``email`` is ``None`` for a team member who joined
    before memberships recorded one; ``role`` is ``None`` for someone who is only on the email list."""

    email: str | None
    role: WorkspaceRole | None = None
    user_id: str | None = None


@dataclass(frozen=True, slots=True)
class AccessChange:
    """Who keeps, loses and gains a company when its team (or who in it may use it) changes.

    An operator is shown this before the change, and the change carries :attr:`digest` back: when the
    people moved in between, the digests differ and nothing is changed, so nobody gains or loses access
    without an operator having seen it."""

    company_id: str
    workspace_id: str | None
    access: TeamAccess
    keeps: tuple[AccessPerson, ...] = ()
    loses: tuple[AccessPerson, ...] = ()
    gains: tuple[AccessPerson, ...] = ()

    @property
    def digest(self) -> str:
        lines = [self.company_id, self.workspace_id or "-", str(self.access)]
        for name, people in (("keeps", self.keeps), ("loses", self.loses), ("gains", self.gains)):
            lines.extend(sorted(f"{name} {p.email or '-'} {p.user_id or '-'} {p.role.value if p.role else '-'}"
                                for p in people))
        return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
