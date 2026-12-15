"""Platform-only admin routes: operators, GDPR forget, Celery job status.

Lives outside ``aura_core`` because it talks to SQLAlchemy, JWT refresh
storage, and Celery (ADR-002).
"""

import hashlib
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from services.jwt_auth import mark_account_erased, revoke_all_devices_for_uid, revoke_all_for_uid
from services.rbac import (
    CONSOLE_MIN_ROLE,
    ROLE_HIERARCHY,
    _email_list,
    configured_identities,
    granted_role,
    require_role,
)

logger = logging.getLogger("aura.admin_platform")

router = APIRouter(prefix="/api/v3/admin", tags=["admin-platform"])

_ASSIGNABLE = ("User", "Developer", "Admin", "SuperAdmin")


class RolePatch(BaseModel):
    role: str = Field(min_length=1, max_length=32)


def last_superadmin_block(
    *,
    target_role: str,
    remaining: int,
    actor_email: str | None = None,
    target_email: str | None = None,
    new_role: str | None = None,
    action: str = "demote",
) -> str | None:
    """Refuse actions that would leave the deployment with zero SuperAdmins."""
    if target_role != "SuperAdmin":
        return None
    if action == "forget" and remaining <= 1:
        return "cannot forget the last SuperAdmin"
    if action == "demote" and new_role != "SuperAdmin":
        if remaining <= 1:
            return "cannot demote the last SuperAdmin"
        if actor_email and target_email and actor_email == target_email:
            return "cannot change your own SuperAdmin role"
    return None


def _client_ip(request: Request) -> str | None:
    """The caller's address as the trusted proxy saw it, the way ``aura_core/api/v3``'s
    ``client_ip`` names it for every audit record (never ``request.client.host`` alone)."""
    from aura_core.config import load_settings
    from aura_core.security.rate_limit import extract_client_ip

    try:
        return str(extract_client_ip(
            request.headers,
            peer=request.client.host if request.client else None,
            trusted_proxies=load_settings(validate=False).security.trusted_proxy_count,
        ))
    except Exception:  # noqa: BLE001 -- an address is context, not a reason to lose the record
        return None


async def _audit(
    request: Request, user_info: dict, action: str, resource: str, outcome: str,
    detail: dict | None = None,
) -> None:
    """One audit event for an Access-page mutation (INT-107), shaped like ``audit_admin`` in
    ``aura_core/api/v3.py``: the operator as actor, never a secret or token. A failed write is
    logged and does not undo the action, as there."""
    from aura_core.ports.runtime import AuditEvent

    container = getattr(request.app.state, "aura", None)
    audit = getattr(container, "audit", None)
    if audit is None:
        return
    try:
        await audit.record(AuditEvent(
            action=action,
            actor=user_info.get("email") or str(user_info.get("uid") or ""),
            actor_role=user_info.get("role") or "",
            resource=resource,
            outcome=outcome,
            correlation_id=request.headers.get("x-correlation-id") or "",
            source_ip=_client_ip(request),
            detail=detail,
        ))
    except Exception:
        logger.debug("admin audit write failed", extra={"action": action}, exc_info=True)


def _erased_pseudonym(subject: str) -> str:
    """The name an erased person's own audit events are given (``_erase_core``'s
    ``audit_actor``), so the record of erasing them does not keep the identity it erased."""
    return "erased:" + hashlib.sha256(subject.encode("utf-8")).hexdigest()[:12]


#: Approval kinds only a SuperAdmin may decide -- the same set ``aura_core/api/admin.py`` gates the
#: decide route on (``_SUPER_ADMIN_APPROVAL_KINDS``); everything else an Admin may decide.
_SUPER_ADMIN_APPROVAL_KINDS = frozenset({"connector_registration", "blueprint_deployment"})


async def other_approver_exists(requester: str, kind) -> bool:
    """Whether anyone besides ``requester`` (an email or auth subject, as
    ``ApprovalService.request(requested_by=...)`` records it) holds the role that may decide an
    approval of ``kind``: SuperAdmin for the Track AP kinds, Admin otherwise (INT-106).

    The ``ApprovalService`` check, so a self-approval is refused while someone else could decide.
    Counts everyone the env lists and roles.json grant the role to -- signed in yet or not -- and
    everyone the Access page assigned it, each person once. Raises when the directory cannot be
    read, so the service refuses the self-approval with a retryable error rather than guessing."""
    from infrastructure.db.base import get_session_factory, is_configured

    needed = "SuperAdmin" if str(kind) in _SUPER_ADMIN_APPROVAL_KINDS else "Admin"
    requester = (requester or "").strip()
    known: set[str] = set()
    if is_configured():
        async with get_session_factory()() as db:
            for user, role, _ in await _operators(db):
                names = {user.email, user.auth_subject}
                known |= names
                if requester not in names and ROLE_HIERARCHY[role] >= ROLE_HIERARCHY[needed]:
                    return True
    for name in configured_identities() - known:
        # Not signed in yet (no row): the configuration alone names them. An email or a uid.
        role, _ = granted_role(name, name)
        if name != requester and ROLE_HIERARCHY[role] >= ROLE_HIERARCHY[needed]:
            return True
    return False


def _forbid(message: str) -> HTTPException:
    return HTTPException(status_code=403, detail=message)


def _unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail="operator directory requires Postgres")


async def _session():
    from infrastructure.db.base import get_db, is_configured

    if not is_configured():
        raise _unavailable()
    async for session in get_db():
        yield session


#: Where a role came from when the Access page assigned it.
ACCESS_PAGE = "Access page"


def effective_role(user) -> tuple[str, str | None]:
    """A user row's resolved role and what grants it.

    The same resolution sign-in performs (``services.rbac.get_user_role``): the highest of what
    the env lists / roles.json grant and what the Access page assigned. ``users.role`` only
    counts when ``role_assigned_at`` is set -- older rows hold roles a sign-in copied there.
    """
    granted, source = granted_role(user.email, user.auth_subject)
    assigned = user.role if user.role_assigned_at is not None else None
    if assigned in ROLE_HIERARCHY and ROLE_HIERARCHY[assigned] > ROLE_HIERARCHY[granted]:
        return assigned, ACCESS_PAGE
    return granted, source


async def _operators(db) -> list:
    """Users whose resolved role is console-capable, with that role and its source."""
    from infrastructure.db.models import User

    named = configured_identities()
    conditions = [User.role_assigned_at.is_not(None)]
    if named:
        conditions += [User.email.in_(named), User.auth_subject.in_(named)]
    rows = await db.execute(select(User).where(or_(*conditions)))
    operators = []
    for user in rows.scalars():
        role, source = effective_role(user)
        if ROLE_HIERARCHY[role] >= ROLE_HIERARCHY[CONSOLE_MIN_ROLE]:
            operators.append((user, role, source))
    return operators


async def _superadmin_count(db) -> int:
    """How many people would still be SuperAdmin: assigned ones plus everyone the env grants it
    to, whether or not they have signed in yet."""
    emails = {user.email for user, role, _ in await _operators(db) if role == "SuperAdmin"}
    return len(emails | set(_email_list("SUPERADMIN_EMAILS")))


@router.get("/operators")
async def list_operators(user_info: dict = Depends(require_role("Admin"))):
    try:
        from infrastructure.db.base import get_session_factory, is_configured

        if not is_configured():
            return {"operators": []}
        async with get_session_factory()() as db:
            operators = [
                {
                    "email": user.email,
                    "auth_subject": user.auth_subject,
                    "display_name": user.display_name,
                    "role": role,
                    "granted_by": source,
                }
                for user, role, source in await _operators(db)
            ]
        return {"operators": operators}
    except HTTPException:
        raise
    except Exception:
        # Not ``[]`` with 200: the Access page would show "nobody has access", which is
        # indistinguishable from a real, empty directory (audit INT-034). The cause stays in the
        # log, not in the response.
        logger.exception("operator directory lookup failed")
        raise HTTPException(
            status_code=503,
            detail={
                "error": "operator_directory_unavailable",
                "message": "The operator directory could not be read. Try again shortly.",
                "retryable": True,
            },
        )


@router.patch("/operators/{email}/role")
async def assign_role(
    email: str,
    payload: RolePatch,
    request: Request,
    user_info: dict = Depends(require_role("SuperAdmin")),
):
    """Assign a role on the Access page.

    It takes effect at the person's next sign-in or token refresh (within the 15-minute
    access-token lifetime): every token issue resolves the role again, including this assignment.
    A role the env lists or roles.json grant is a floor the page cannot lower -- the refusal names
    the source to change instead.
    """
    if payload.role not in _ASSIGNABLE:
        raise HTTPException(status_code=422, detail={"allowed": list(_ASSIGNABLE)})

    from infrastructure.db.base import get_session_factory, is_configured
    from infrastructure.db.models import User

    if not is_configured():
        raise _unavailable()

    async with get_session_factory()() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user is None:
            raise HTTPException(
                status_code=404,
                detail="no user with that email -- they must sign in once before a role can be "
                "assigned",
            )

        current, _ = effective_role(user)
        floor, source = granted_role(user.email, user.auth_subject)
        if ROLE_HIERARCHY[payload.role] < ROLE_HIERARCHY[floor]:
            raise HTTPException(
                status_code=409,
                detail=f"{user.email} is granted {floor} by {source}; remove them there to "
                "lower their role",
            )

        remaining = await _superadmin_count(db) if current == "SuperAdmin" else 0
        blocked = last_superadmin_block(
            target_role=current,
            remaining=remaining,
            actor_email=user_info.get("email"),
            target_email=user.email,
            new_role=payload.role,
            action="demote",
        )
        if blocked:
            raise _forbid(blocked)

        if payload.role == "User":
            user.role = "User"
            user.role_assigned_at = None
            user.role_assigned_by = None
        else:
            user.role = payload.role
            user.role_assigned_at = datetime.now(timezone.utc)
            user.role_assigned_by = user_info.get("email")
        await db.commit()
        role, granted_by = effective_role(user)
        revoked = {"sessions": 0, "devices": 0}
        if ROLE_HIERARCHY[role] < ROLE_HIERARCHY[current]:
            # A demotion otherwise waits for the next refresh, and a paired desktop's 30-day
            # device token has none. Ending both makes it take effect at once, apart from the
            # current 15-minute access token.
            revoked = {
                "sessions": revoke_all_for_uid(user.auth_subject),
                "devices": revoke_all_devices_for_uid(user.auth_subject),
            }
        await _audit(
            request, user_info, "admin.operator.role", f"user:{user.auth_subject}", "ok",
            detail={"from": current, "to": role, "requested": payload.role,
                    "granted_by": granted_by, "revoked": revoked},
        )
        return {"email": user.email, "role": role, "granted_by": granted_by, "revoked": revoked}


#: Rows a page of the user directory holds at most.
MAX_DIRECTORY_PAGE = 100


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/users")
async def list_users(
    q: str = "", limit: int = 50, after: str | None = None,
    user_info: dict = Depends(require_role("SuperAdmin")),
):
    """Every person who has signed in, by email, so the Users page can show who exists instead of
    needing the exact address. ``q`` matches part of an email or name (case-insensitive); ``after``
    is the last email of the previous page. Only people who signed in appear: an account is made by
    signing in, and there is nothing to plan for before that."""
    from infrastructure.db.base import get_session_factory, is_configured
    from infrastructure.db.models import User

    if not is_configured():
        raise _unavailable()
    limit = max(1, min(int(limit), MAX_DIRECTORY_PAGE))
    needle = (q or "").strip()[:200]
    statement = select(User).order_by(func.lower(User.email), User.id).limit(limit + 1)
    if needle:
        pattern = f"%{_like_escape(needle.lower())}%"
        statement = statement.where(or_(
            func.lower(User.email).like(pattern, escape="\\"),
            func.lower(User.display_name).like(pattern, escape="\\"),
        ))
    if after:
        statement = statement.where(func.lower(User.email) > after.strip().lower())
    try:
        async with get_session_factory()() as db:
            found = list((await db.execute(statement)).scalars().all())
    except Exception:
        logger.exception("user directory lookup failed")
        raise HTTPException(status_code=503, detail={
            "error": "user_directory_unavailable",
            "message": "The user directory could not be read. Try again shortly.", "retryable": True,
        })
    page = found[:limit]
    users = []
    for user in page:
        role, granted_by = effective_role(user)
        users.append({
            "email": user.email, "subject": user.auth_subject, "display_name": user.display_name,
            "role": role, "granted_by": granted_by,
            "created_at": user.created_at.isoformat() if getattr(user, "created_at", None) else None,
        })
    return {"users": users, "next": page[-1].email if len(found) > limit and page else None}


class SignInInvite(BaseModel):
    email: str = Field(min_length=3, max_length=320)


@router.post("/users/invite-signin")
async def invite_to_sign_in(
    payload: SignInInvite, request: Request, user_info: dict = Depends(require_role("SuperAdmin")),
):
    """For someone who has no account yet: email them to sign in once, so their plan can be set up
    afterwards. Nothing is created. 409 if they already have an account."""
    from infrastructure.db.base import get_session_factory, is_configured
    from infrastructure.db.models import User

    if not is_configured():
        raise _unavailable()
    email = payload.email.strip()
    if any(c in email for c in "\r\n,;<> \t") or "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise HTTPException(status_code=422, detail="that is not a valid email address")
    container = getattr(request.app.state, "aura", None)
    notifier = getattr(getattr(container, "billing", None), "notifier", None) or getattr(container, "notifier", None)
    if notifier is None:
        raise HTTPException(status_code=503, detail={
            "error": "email_unavailable", "message": "Email is not turned on for this deployment.", "retryable": False,
        })
    async with get_session_factory()() as db:
        existing = (await db.execute(select(User).where(func.lower(User.email) == email.lower()))).scalars().first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="they already have an account; find them in the user list")
    before = getattr(notifier, "failures", 0)
    await notifier.sign_in_invite(email, user_info.get("email"))
    if getattr(notifier, "failures", 0) > before:
        raise HTTPException(status_code=502, detail={
            "error": "email_failed", "message": "The email could not be sent. Try again shortly.", "retryable": True,
        })
    await _audit(request, user_info, "admin.user.invite_signin", "user:invited", "ok", detail={"email_domain": email.rsplit("@", 1)[-1]})
    return {"email": email, "sent": True}


@router.get("/users/lookup")
async def lookup_user(email: str, user_info: dict = Depends(require_role("SuperAdmin"))):
    """Find one person by the email they signed in with: their account subject (which the plan
    routes take), name and effective role. Exact match, case-insensitive. 404 for someone who has
    never signed in -- they have no account, plan or role to change yet."""
    from infrastructure.db.base import get_session_factory, is_configured
    from infrastructure.db.models import User

    wanted = (email or "").strip()
    if not wanted or len(wanted) > 320:
        raise HTTPException(status_code=422, detail="an email is needed")
    if not is_configured():
        raise _unavailable()
    async with get_session_factory()() as db:
        result = await db.execute(select(User).where(func.lower(User.email) == wanted.lower()))
        user = result.scalars().first()
    if user is None:
        raise HTTPException(status_code=404, detail="no user with that email -- they must sign in once first")
    role, granted_by = effective_role(user)
    return {
        "email": user.email,
        "subject": user.auth_subject,
        "display_name": user.display_name,
        "role": role,
        "granted_by": granted_by,
    }


@router.post("/operators/{email}/revoke-sessions")
async def revoke_sessions(
    email: str, request: Request, user_info: dict = Depends(require_role("SuperAdmin")),
):
    from infrastructure.db.base import get_session_factory, is_configured
    from infrastructure.db.models import User

    if not is_configured():
        raise _unavailable()
    factory = get_session_factory()
    async with factory() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=404, detail="operator not found")
        revoked = revoke_all_for_uid(user.auth_subject)
    await _audit(request, user_info, "admin.operator.revoke_sessions", f"user:{user.auth_subject}", "ok",
                 detail={"revoked": revoked})
    return {"email": email, "revoked": revoked}


#: What erasure does not reach yet, reported with every result rather than claimed as done.
NOT_ERASED = (
    # D-3 (owner decision 2026-12-10): the bare rating and its date stay, under an owner shared by
    # every erased person; the prompt, response, correction, comment and turn link are removed.
    "feedback ratings (the rating and its date only; the text and every link to you are removed)",
    "audit log events (kept; the actor is pseudonymised and the source IP dropped)",
    "team and billing records keep the opaque account id of who created or invited (no name, email or content)",
    "LLM response cache (expires within an hour)",
    "conversation transcripts never synced to this server (expire after 30 days)",
)


#: What an *archived* account still holds. Replaces NOT_ERASED on the archive path, where the answer is
#: "everything, in an archive" rather than a short list of exceptions.
ARCHIVED_RETAINED = (
    "memories, knowledge documents, transcripts, synced records and audit events (archived under the "
    "account's owner key; unreachable until an approved restore request)",
    "billing history",
    "permanent erasure is not enabled: it needs an approved retention policy (decision register, D-ARCH-3)",
)


async def _erase_core(
    container, owner: str, conversation_ids: set[str], *, aliases: set[str] | frozenset[str] = frozenset(),
) -> tuple[dict, list]:
    """Erase ``owner`` from the aura_core stores: memories and their vectors, knowledge documents
    with every chunk, vector, lexical entry and graph fact, agent-written personal-OS records,
    the server-side transcript of each known conversation, the telemetry of those conversations,
    and the owner's identity in the audit log (``aliases``: the other names the actor column may
    carry, such as the email). Returns counts and the stores that failed, so a failure is
    reported instead of swallowed."""
    import hashlib

    from aura_core.domain.identifiers import SessionId, UserId

    owner_id = UserId(owner)
    counts: dict = {}
    failed: list = []

    async def step(name, run):
        try:
            counts[name] = await run()
        except Exception:
            logger.exception("erasure step failed", extra={"step": name})
            failed.append(name)

    async def drain(store):
        removed = 0
        while records := await store.list_for_owner(owner_id, limit=100):
            deleted = [await store.delete(r.id, owner_id=owner_id) for r in records]
            if not any(deleted):
                raise RuntimeError("personal-OS records could not be deleted")
            removed += sum(deleted)
        return removed

    async def personal_os():
        # The synced tables (ADR-032): this tombstones and blanks the ciphertext; the `users`
        # row's cascade below then removes the rows and the user's data keys outright. The old
        # server-only table is still cleared until it is dropped.
        removed = await drain(container.personal_os_store)
        legacy = getattr(container, "legacy_personal_os_store", None)
        if legacy is not None:
            removed += await drain(legacy)
        return removed

    async def conversations():
        sessions = conversation_ids | {"default_session"}
        for session_id in sessions:
            await container.episodic.clear(SessionId(session_id), owner_id)
        return len(sessions)

    # One stable pseudonym per subject (audit FSA-016), shared by the audit log and the outbox entries
    # still waiting to write audit rows, so both name the erased person the same way.
    pseudonym = "erased:" + hashlib.sha256(owner.encode("utf-8")).hexdigest()[:12]
    names = list(dict.fromkeys([owner, *sorted(a for a in aliases if a)]))

    def files_directory():
        # R14 / ST-022: the person's own directory under the per-user files root, with everything in it.
        import shutil
        from pathlib import Path

        from aura_core.tools.per_user_workspace import user_directory_name

        tools_settings = container.settings.tools
        if not (tools_settings.files_root and tools_settings.files_per_user):
            return 0
        root = Path(tools_settings.files_root).resolve()
        directory = (root / user_directory_name(owner)).resolve()
        if directory.parent != root or not directory.is_dir():
            return 0
        shutil.rmtree(directory)
        return 1

    async def audit_actor():
        # The events stay (who did what to the system is a security record); the identity in
        # them goes (audit FSA-016). One stable pseudonym per subject keeps an actor's events
        # correlatable without naming them.
        return sum([
            await container.audit.pseudonymise_actor(name, pseudonym)
            for name in dict.fromkeys([owner, *sorted(a for a in aliases if a)])
        ])

    await step("memories", lambda: container.memory.forget_owner(owner_id))
    await step("documents", lambda: container.knowledge.erase_owner(owner_id))
    await step("personal_os_records", personal_os)
    await step("conversations", conversations)
    await step("telemetry_turns", lambda: container.telemetry_sink.purge_sessions(conversation_ids))
    make_ref = getattr(container, "owner_ref", None)
    owner_ref = make_ref(owner) if make_ref is not None else None
    if owner_ref:
        # A turn's usage is tied to its owner by a keyed reference (migration 0033). It is
        # pseudonymous personal data, and `purge_sessions` cannot find a session the server never
        # learned the id of, so the reference is what erasure deletes by.
        await step("telemetry_owner_turns", lambda: container.telemetry_sink.purge_owner(owner_ref))
    sharing = getattr(container, "sharing", None)
    if sharing is not None:
        # Copies they shared into teams are theirs to take back (review F1#7).
        await step("shared_chats", lambda: sharing.store.delete_by_sharer(owner))
    consent_store = getattr(container, "engineer_consent", None)
    if consent_store is not None:
        # D-03: the record of agreeing to send code to Anthropic is personal data too.
        await step("engineer_consent", lambda: consent_store.delete_for_owner(owner_id))
    cloud_manager = getattr(container, "workspace_manager", None)
    if cloud_manager is not None:
        # ADR-072 WP-05: the person's workspaces (Docker checkouts included, not only cloud ones, so
        # no aura_agent_workspaces row or on-host checkout outlives the account), their cloud
        # sandboxes and saved checkpoints at the vendor. First,
        # and a vendor refusal fails the step (so the account row stays and the call can be retried)
        # rather than leaving a person's code at a vendor with nothing that names it.
        await step("cloud_sandboxes", lambda: cloud_manager.erase_owner(owner_id))
    cloud_retention = getattr(container, "cloud_retention", None)
    if cloud_retention is not None:
        # ADR-072 WP-07: every cloud session of the person (archived too), with its chat and turn
        # logs. After the sandbox step above, which already removed their vendor objects; a session
        # that cannot be removed fails the step so the account row stays and the call can be retried.
        await step("cloud_sessions", lambda: cloud_retention.erase_owner(owner))
    cloud_consent = getattr(container, "cloud_consent", None)
    if cloud_consent is not None:
        await step("cloud_consent", lambda: cloud_consent.delete_for_owner(owner_id))
    sandbox_usage = getattr(container, "sandbox_usage", None)
    if sandbox_usage is not None:
        await step("sandbox_usage", lambda: sandbox_usage.delete_for_owner(owner))
    custom_agents = getattr(container, "custom_agents", None)
    if custom_agents is not None:
        # The instructions a person wrote into their own agents are theirs (migration 0036).
        await step("custom_agents", lambda: custom_agents.delete_for_owner(owner_id))
    notification_store = getattr(container, "notification_store", None)
    if notification_store is not None:
        await step("notifications", lambda: notification_store.delete_for_owner(owner_id))
    notification_settings = getattr(container, "notification_settings", None)
    if notification_settings is not None:
        await step("notification_settings", lambda: notification_settings.delete(owner_id))
    model_settings = getattr(container, "model_settings", None)
    if model_settings is not None:
        await step("model_settings", lambda: model_settings.delete(owner_id))
    approval_ledger = getattr(container, "approval_ledger", None)
    if approval_ledger is not None:
        await step("tool_approvals", lambda: approval_ledger.delete_for_owner(owner_id))
    push = getattr(container, "push_notifier", None)
    if push is not None:
        # The device token is a stable identifier of the person's phone (migration 0042).
        await step("push_devices", lambda: push.erase_user(owner))
    remote = getattr(container, "remote_control", None)
    if remote is not None:
        # Pairing keys, links, and the sessions, events, file diffs and commands under them. These
        # tables key on a plain text owner with no FK to users, so the account-row cascade never
        # reaches them.
        await step("remote_control", lambda: remote.delete_for_owner(owner))
    runs = getattr(container, "agent_runs", None)
    if runs is not None:
        await step("agent_runs", lambda: runs.delete_for_user(owner_id))
    token_limits = getattr(getattr(container, "plans", None), "token_limits", None)
    if token_limits is not None:
        await step("token_limits", lambda: token_limits.delete(owner))
    documents = getattr(container, "generated_documents", None)
    if documents is not None:
        # The PDFs an agent wrote for the person (ADR-074, migration 0051). The owner decided
        # they go with the account; the table keys on a plain text owner with no FK to users, so
        # the account-row cascade never reaches it.
        await step("generated_documents", lambda: documents.delete_all_for_owner(owner))
    skills_store = getattr(container, "skills_store", None)
    if skills_store is not None:
        # ADR-076 (migration 0055): the skills a person approved and the proposals waiting for them.
        # Both tables key on a plain text owner with no FK to users, so the account-row cascade
        # never reaches them.
        await step("skills", lambda: skills_store.delete_for_owner(owner_id))
    tool_usage = getattr(container, "tool_usage", None)
    if tool_usage is not None:
        # FR-TL-02 (migration 0056): the person's per-tool daily call counts, keyed on the plain user
        # id. ``None`` when no daily cap is configured, since no counter is built then.
        await step("tool_usage", lambda: tool_usage.delete_all_for_owner(owner))
    feedback =getattr(container, "feedback", None)
    if feedback is not None and hasattr(feedback, "deidentify_owner"):
        # D-3 / ST-003: keep the rating and its date, drop the person's words and every link to them.
        await step("feedback_deidentified", lambda: feedback.deidentify_owner(owner_id))
    idempotency = getattr(container, "idempotency", None)
    if idempotency is not None and hasattr(idempotency, "delete_for_owner"):
        # ST-003: a key keeps the response body it replays, which can hold the person's data.
        await step("idempotency_keys", lambda: idempotency.delete_for_owner(owner_id))
    outbox = getattr(container, "event_outbox", None)
    if outbox is not None and hasattr(outbox, "erase_owner"):
        # ST-003: undelivered events. Theirs go; a tool-call journal that would otherwise write
        # un-pseudonymised audit rows after this erasure is rewritten with the same pseudonym.
        await step("event_outbox", lambda: outbox.erase_owner(names, pseudonym=pseudonym))
    sources = getattr(container, "sources", None)
    if sources is not None and hasattr(sources, "remove_owner"):
        # KAN-227: a knowledge source the person registered (a URL they pointed AURA at). The table
        # keys on a plain text owner with no FK to users, so the account-row cascade misses it.
        await step("knowledge_sources", lambda: sources.remove_owner(owner_id))
    tenancy = getattr(container, "tenancy", None)
    if tenancy is not None and hasattr(getattr(tenancy, "store", None), "erase_user"):
        # KAN-227: their membership rows and the invites they sent, accepted or were sent (an invite
        # holds an email address). Membership also cascades from the users row, but a person with
        # no users row (`unknown_user_ok`) never reached that cascade.
        await step("team_memberships_and_invites", lambda: tenancy.store.erase_user(owner, emails=names))
    settings = getattr(container, "settings", None)
    if settings is not None and getattr(settings.tools, "files_per_user", False):
        import asyncio

        await step("files_directory", lambda: asyncio.to_thread(files_directory))
    await step("audit_events_pseudonymised", audit_actor)
    return counts, failed


async def erase_account(container, subject: str, *, unknown_user_ok: bool = False) -> dict:
    """Erase the user ``subject`` names (an auth subject or an email). Returns counts only.

    1. the aura_core stores are erased (``_erase_core``);
    2. refresh tokens and every paired device are revoked;
    3. the ``users`` row is deleted, which removes every v2 row the user owns -- all synced
       tables, insights, the GitHub link -- through the schema's ``ON DELETE CASCADE``.

    If any store fails, the ``users`` row is kept so the same call can be retried, and the
    result says ``forgotten: false`` and which stores failed. What erasure still does not reach
    is listed in ``not_erased`` on every result.

    Shared by the operator route below and the user's own ``POST /api/v3/account/delete``
    (``api/account.py``). ``unknown_user_ok`` is for the latter: a caller holding a valid token
    for a subject with no ``users`` row (one that never synced) still has aura_core data and
    sessions to erase, where an operator's unknown subject is more likely a typo -- 404.
    """
    from infrastructure.db.base import get_session_factory, is_configured
    from infrastructure.db.models import Message, User

    counts: dict = {"sessions": 0, "devices": 0, "user": 0}
    failed: list = []

    async def erase_everything_but_the_row(auth_subject: str, conversation_ids: set, email: str | None = None) -> None:
        tenancy = getattr(container, "tenancy", None)
        if tenancy is not None:
            # A team cannot lose its only Owner to an erasure, the operator's included (SaaS
            # P1-F1 review #7): hand the team over or delete it first. Nothing is erased here.
            owned = await tenancy.sole_ownerships(auth_subject)
            if owned:
                raise HTTPException(status_code=409, detail={
                    "error": "owns_team_workspaces",
                    "workspaces": [{"id": ws.id, "name": ws.name} for ws in owned],
                })
        if container is not None:
            core, core_failed = await _erase_core(
                container, auth_subject, conversation_ids, aliases={email} if email else frozenset(),
            )
            counts.update(core)
            failed.extend(core_failed)
        else:
            failed.append("aura_core stores (no container on this app)")
        counts["sessions"] = revoke_all_for_uid(auth_subject)
        counts["devices"] = revoke_all_devices_for_uid(auth_subject)
        # Live access tokens too, so another signed-in device cannot recreate the account
        # in the minutes before its token expires.
        try:
            mark_account_erased(auth_subject)
        except Exception:
            logger.exception("erasure step failed", extra={"step": "access_tokens"})
            failed.append("access_tokens")

    if is_configured():
        async with get_session_factory()() as db:
            result = await db.execute(
                select(User).where((User.auth_subject == subject) | (User.email == subject))
            )
            user = result.scalar_one_or_none()
            if user is None:
                if not unknown_user_ok:
                    raise HTTPException(status_code=404, detail="user not found")
                await erase_everything_but_the_row(subject, set())
            else:
                current, _ = effective_role(user)
                if current == "SuperAdmin":
                    blocked = last_superadmin_block(
                        target_role=current, remaining=await _superadmin_count(db), action="forget",
                    )
                    if blocked:
                        raise _forbid(blocked)
                conversation_ids = set(
                    (await db.execute(
                        select(Message.conversation_id).where(Message.user_id == user.id).distinct()
                    )).scalars()
                )
                await erase_everything_but_the_row(user.auth_subject, conversation_ids, user.email)
                if not failed:
                    await db.delete(user)
                    await db.commit()
                    counts["user"] = 1
    else:
        await erase_everything_but_the_row(subject, set())
    return {
        "forgotten": not failed,
        "counts": counts,
        "failed": failed,
        "not_erased": list(NOT_ERASED),
    }


async def archive_account(container, subject: str, *, actor: str, unknown_user_ok: bool = False) -> dict:
    """Delete an account by archiving it (decision register: archive, never erase).

    What changes: the ``users`` row becomes ``status='deleted'`` with ``archived_at``/``archive_id``;
    an ``aura_archives`` manifest row (scope ``account``) records who was archived, by whom, and a snapshot
    of their team memberships; their personal workspace is archived; the chats they shared into teams are
    hidden (reason ``account_deleted``) and their quota freed; their team seats are released; refresh
    tokens, devices and live access tokens are revoked. The account can never sign in again
    (``get_or_create_user`` refuses it), and nothing resolves it: no request, sync, retrieval scope or cache.

    What does **not** change: no memory, document, transcript, synced row or audit row is deleted. They
    stay under the account's never-reused owner key and are reachable only through an approved restore
    request. Permanent erasure is not enabled; :func:`erase_account` is the unwired permanent path.
    ``not_erased`` says so on every result. Idempotent: a second call finds the row archived and reports it.
    """
    import json
    import secrets

    from sqlalchemy import text

    from aura_core.domain.sharing import REVOKED_ACCOUNT_DELETED
    from infrastructure.db.base import get_session_factory, is_configured

    counts: dict = {"sessions": 0, "devices": 0, "user": 0, "shared_chats_hidden": 0, "seats_released": 0,
                    "workspaces_archived": 0}
    failed: list = []
    now = datetime.now(timezone.utc)
    archive_id = secrets.token_hex(12)
    tenancy = getattr(container, "tenancy", None)

    async def step(name, run):
        try:
            counts[name] = await run()
        except Exception:
            logger.exception("archive step failed", extra={"step": name})
            failed.append(name)

    async def archive_everything_but_the_row(owner: str) -> list:
        snapshot: list = []
        if tenancy is not None:
            owned = await tenancy.sole_ownerships(owner)
            if owned:
                raise HTTPException(status_code=409, detail={
                    "error": "owns_team_workspaces",
                    "workspaces": [{"id": ws.id, "name": ws.name} for ws in owned],
                })
            for ws, member in await tenancy.store.memberships_of(owner):
                snapshot.append({"workspace_id": ws.id, "kind": ws.kind.value, "role": member.role.value})

            async def leave_and_archive() -> int:
                n = 0
                for item in snapshot:
                    if item["kind"] == "personal":
                        n += bool(await tenancy.store.archive_workspace(
                            item["workspace_id"], archive_id=secrets.token_hex(12), archived_by=actor,
                            reason="account deleted", at=now))
                    else:
                        await tenancy.store.remove_member(item["workspace_id"], owner)
                return n

            await step("workspaces_archived", leave_and_archive)
            counts["seats_released"] = sum(1 for i in snapshot if i["kind"] != "personal")
        sharing = getattr(container, "sharing", None)
        if sharing is not None:
            await step("shared_chats_hidden", lambda: sharing.store.revoke_by_sharer(
                owner, reason=REVOKED_ACCOUNT_DELETED, now=now))
        counts["sessions"] = revoke_all_for_uid(owner)
        counts["devices"] = revoke_all_devices_for_uid(owner)
        try:
            mark_account_erased(owner)
        except Exception:
            logger.exception("archive step failed", extra={"step": "access_tokens"})
            failed.append("access_tokens")
        return snapshot

    already = False
    if is_configured():
        from infrastructure.db.models import User

        async with get_session_factory()() as db:
            user = (await db.execute(
                select(User).where((User.auth_subject == subject) | (User.email == subject))
            )).scalar_one_or_none()
            if user is None:
                if not unknown_user_ok:
                    raise HTTPException(status_code=404, detail="user not found")
                await archive_everything_but_the_row(subject)
            elif user.status == "deleted":
                already = True
            else:
                current, _ = effective_role(user)
                if current == "SuperAdmin":
                    blocked = last_superadmin_block(
                        target_role=current, remaining=await _superadmin_count(db), action="forget",
                    )
                    if blocked:
                        raise _forbid(blocked)
                snapshot = await archive_everything_but_the_row(user.auth_subject)
                if not failed:
                    await db.execute(text(
                        "INSERT INTO aura_archives (id, scope_type, scope_id, attributed_type, attributed_id, "
                        "archived_by, archived_at, reason, state, owner_snapshot) VALUES (:id, 'account', :sid, "
                        "'account', :sid, :by, :at, 'account deleted', 'archived', CAST(:snap AS jsonb))"),
                        {"id": archive_id, "sid": user.auth_subject, "by": actor, "at": now,
                         "snap": json.dumps(snapshot)})
                    await db.execute(text(
                        "UPDATE users SET status = 'deleted', archived_at = :at, archive_id = :id WHERE id = :uid"),
                        {"at": now, "id": archive_id, "uid": user.id})
                    await db.commit()
                    counts["user"] = 1
    else:
        await archive_everything_but_the_row(subject)
    return {
        "forgotten": not failed,   # kept for the app: the account is closed and signed out
        "archived": not failed,
        "already_archived": already,
        "archive_id": archive_id if (not failed and not already) else None,
        "counts": counts,
        "failed": failed,
        "not_erased": list(ARCHIVED_RETAINED),
    }


@router.post("/users/{subject}/forget")
async def forget_user(
    subject: str, request: Request, user_info: dict = Depends(require_role("SuperAdmin")),
):
    """Erase a user. Returns counts only — never content.

    Used to soft-delete six sync tables and answer ``forgotten: true`` while the user's memories
    (and their vectors), knowledge documents, server-side transcripts, agent-written records,
    projects and goals, device tokens and the ciphertext itself all stayed. What it does now is
    ``erase_account``'s docstring.

    Audited (INT-107) under the erased person's pseudonym, not their subject or email: the
    record that someone was erased must not keep who they were. Counts only, as returned.
    """
    result = await archive_account(getattr(request.app.state, "aura", None), subject,
                                   actor=str(user_info.get("uid") or user_info.get("email") or "operator"))
    await _audit(
        request, user_info, "admin.user.forget", f"user:{_erased_pseudonym(subject)}",
        "ok" if result["forgotten"] else "partial",
        detail={"forgotten": result["forgotten"], "failed": list(result["failed"]),
                "counts": dict(result["counts"])},
    )
    return result


@router.get("/jobs/{task_id}")
async def job_status(task_id: str, user_info: dict = Depends(require_role("Admin"))):
    try:
        from celery.result import AsyncResult
        from celery_app import celery_app

        result = AsyncResult(task_id, app=celery_app)
        payload = {"task_id": task_id, "state": result.state}
        if result.successful():
            payload["result"] = result.result
        return payload
    except Exception:
        return {"task_id": task_id, "state": "UNKNOWN"}


@router.get("/me")
async def whoami(user_info: dict = Depends(require_role("Developer")), request: Request = None):
    return {
        "uid": user_info.get("uid"),
        "email": user_info.get("email"),
        "name": user_info.get("name"),
        "role": user_info.get("role"),
        "is_admin": ROLE_HIERARCHY.get(user_info.get("role"), 0) >= ROLE_HIERARCHY["Admin"],
        "is_super_admin": user_info.get("role") == "SuperAdmin",
    }
