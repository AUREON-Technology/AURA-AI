"""Workspace rules: who may create, invite, remove, promote, transfer and delete (ADR-034).

Every decision about a team is made here, over the :class:`~aura_core.ports.tenancy.TenancyStore`
port; the HTTP routes only translate. Invariants this module keeps:

* each person has exactly one personal workspace, which nobody can be invited into, leave or
  delete;
* each team has exactly one Owner -- the Owner cannot be removed or demoted and leaves only after
  transferring ownership;
* a team's members plus its open invites never exceed its seats;
* "no such workspace" and "not a member" are the same error, so the API never confirms that a
  workspace someone does not belong to exists;
* every change is audited, and no audit record carries an invite token;
* an invite never outlives its inviter's authority: removing, demoting or losing an inviter
  revokes their open invites, and accepting re-checks that the inviter could still send it (F9);
* deleting a team erases the knowledge shared under ``workspace:<id>`` first (F10).
"""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass
from typing import Any

from ..domain.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from ..domain.identifiers import UserId
from ..domain.tenancy import (
    INVITE_TTL,
    Invite,
    Membership,
    Workspace,
    WorkspaceKind,
    WorkspaceRole,
    can,
    clean_workspace_name,
    invite_digest,
    is_workspace_id,
    new_invite_token,
    new_workspace_id,
    parse_invite_token,
    workspace_scope,
)
from ..domain.plans import PlanLimitError
from ..observability.logging import get_logger
from ..ports.runtime import AuditEvent

__all__ = ["TenancyService"]

logger = get_logger("tenancy.service")

_NOT_A_MEMBER = "not a member of this workspace"
_INVALID_INVITE = "this invite is no longer valid"
_RANK = {WorkspaceRole.MEMBER: 0, WorkspaceRole.ADMIN: 1, WorkspaceRole.OWNER: 2}
_MAX_EMAIL = 320


@dataclass
class TenancyService:
    store: Any
    clock: Any
    audit: Any
    settings: Any
    #: ``async (workspace_id) -> int``: the team's seats from its plan (``PlanService.seat_limit``,
    #: SaaS P1-C). Unset (tests, no plans wired): ``settings.default_team_seats``.
    seat_limit: Any = None
    #: ``async (workspace_id) -> str``: the plan's id, for the seats refusal's details.
    plan_of: Any = None
    #: ``Notifier`` (SaaS P1-F1): emails an invite to the invitee. Unset: the token is only in
    #: the route's response, as before.
    notifier: Any = None
    #: ``async (UserId) -> int``: erase everything owned by a scope (``KnowledgeEngine.erase_owner``).
    #: Called with the team's ``workspace:<id>`` scope before the team is deleted (F10). Unset
    #: (tests without knowledge): nothing to erase.
    erase_knowledge: Any = None
    #: ``async (workspace_id, now) -> None``: run after a workspace is archived (hide its shares, drop caches).
    workspace_archived: Any = None
    #: ``async (workspace_id) -> None``: told before an Owner transfer, so billing stops charging
    #: the outgoing Owner's saved card (``BillingService.forget_card``, F41). Unset: no billing.
    owner_changing: Any = None
    #: ``async (workspace_id, user_id) -> None``: told after a member leaves or is removed, and for
    #: every member when the team is deleted, so their pending tasks that read the team are
    #: cancelled (``AgentTaskQueue.cancel_team_tasks``; owner decision D-4, AG-123). The membership
    #: change has already happened, so a failure here is logged, never raised: the dispatch-time
    #: recheck in the task runner still refuses those tasks. Unset: no task queue.
    member_removed: Any = None
    #: ``async (workspace_id) -> str | None``: ``"apple"``/``"google"`` while a store subscription the
    #: store keeps renewing exists (``BillingService.live_store_subscription``, D-BILL-3). Unset: no billing.
    store_subscription: Any = None
    #: ``async (workspace_id) -> dict``: told just before a team is deleted, while its billing contact
    #: still exists, so a live store subscription's warning can be emailed (FR-031). Returns detail for
    #: the delete's audit record. A failure stops the delete. Unset: no billing.
    deleting: Any = None

    async def _tell_member_removed(self, workspace_id: str, user_id: str) -> None:
        if self.member_removed is None:
            return
        try:
            await self.member_removed(workspace_id, user_id)
        except Exception:
            logger.warning("cancelling a removed member's team tasks failed", exc_info=True)

    async def is_member(self, user_id: str, workspace_id: str) -> bool:
        """Whether ``user_id`` belongs to ``workspace_id`` now (no audit, no side effects)."""
        if not is_workspace_id(workspace_id):
            return False
        return await self.store.get_membership(workspace_id, user_id) is not None

    async def _no_free_seats(self, workspace_id: str, used: int, allowed: int) -> PlanLimitError:
        plan = await self.plan_of(workspace_id) if self.plan_of is not None else ""
        return PlanLimitError(
            "this workspace has no free seats", limit="seats", plan=plan, used=used, allowed=allowed,
        )

    async def _seats(self, workspace_id: str) -> int:
        if self.seat_limit is not None:
            return await self.seat_limit(workspace_id)
        return self.settings.default_team_seats

    # -- reading --------------------------------------------------------------------------

    async def ensure_personal(self, user_id: str, display_name: str = "") -> Workspace:
        existing = await self.store.personal_workspace(user_id)
        if existing is not None:
            return existing
        now = self.clock.now()
        ws = Workspace(
            id=new_workspace_id(), kind=WorkspaceKind.PERSONAL,
            name=_personal_name(display_name), created_by=user_id, created_at=now,
        )
        try:
            await self.store.create_workspace(ws, Membership(ws.id, user_id, WorkspaceRole.OWNER, now))
        except ConflictError:
            # A concurrent first request made it; theirs is the one.
            raced = await self.store.personal_workspace(user_id)
            if raced is None:
                raise
            return raced
        return ws

    async def list_for(self, user_id: str) -> list[tuple[Workspace, Membership]]:
        await self.ensure_personal(user_id)
        return await self.store.memberships_of(user_id)

    async def resolve(self, user_id: str, workspace_id: str) -> tuple[Workspace, Membership]:
        if not is_workspace_id(workspace_id):
            raise AuthorizationError(_NOT_A_MEMBER)
        membership = await self.store.get_membership(workspace_id, user_id)
        workspace = await self.store.get_workspace(workspace_id) if membership else None
        if membership is None or workspace is None:
            raise AuthorizationError(_NOT_A_MEMBER)
        return workspace, membership

    async def list_members(self, actor: str, workspace_id: str) -> list[Membership]:
        await self.resolve(actor, workspace_id)
        return await self.store.list_members(workspace_id)

    async def list_invites(self, actor: str, workspace_id: str) -> list[Invite]:
        _ws, mine = await self._team(actor, workspace_id)
        self._require(mine.role, "invite")
        now = self.clock.now()
        return [i for i in await self.store.list_invites(workspace_id) if i.is_open(now)]

    async def sole_ownerships(self, user_id: str) -> list[Workspace]:
        """Team workspaces this person owns -- what blocks deleting their account."""
        return [
            ws for ws, m in await self.store.memberships_of(user_id)
            if ws.kind is WorkspaceKind.TEAM and m.role is WorkspaceRole.OWNER
        ]

    # -- changing -------------------------------------------------------------------------

    async def create_team(self, user_id: str, name: str, *, owner_email: str | None = None) -> Workspace:
        now = self.clock.now()
        ws = Workspace(
            id=new_workspace_id(), kind=WorkspaceKind.TEAM, name=clean_workspace_name(name),
            created_by=user_id, created_at=now,
        )
        email = _clean_email(owner_email) if owner_email else None
        await self.store.create_workspace(ws, Membership(ws.id, user_id, WorkspaceRole.OWNER, now, email=email))
        await self._audit("create", user_id, WorkspaceRole.OWNER, ws.id)
        return ws

    async def invite(
        self, actor: str, workspace_id: str, email: str, role: WorkspaceRole, *,
        inviter_email: str | None = None,
    ) -> tuple[Invite, str]:
        _ws, mine = await self._team(actor, workspace_id)
        self._require(mine.role, "invite")
        role = WorkspaceRole(role)
        if role is WorkspaceRole.OWNER:
            raise ValidationError("invite as admin or member; ownership is transferred, not invited")
        address = _clean_email(email)
        now = self.clock.now()
        members = await self.store.list_members(workspace_id)
        open_invites = [i for i in await self.store.list_invites(workspace_id) if i.is_open(now)]
        seats = await self._seats(workspace_id)
        if len(members) + len(open_invites) >= seats:
            # A plan limit (402, limit=seats), which the app words (review C#3).
            raise await self._no_free_seats(workspace_id, len(members) + len(open_invites), seats)
        invite_id, token = new_invite_token()
        invite = Invite(
            invite_id=invite_id, workspace_id=workspace_id, email=address, role=role,
            digest=invite_digest(token), created_by=actor, created_at=now, expires_at=now + INVITE_TTL,
        )
        await self.store.put_invite(invite)
        await self._audit("invite", actor, mine.role, workspace_id, {"invite_id": invite_id, "role": role.value})
        if self.notifier is not None:
            await self.notifier.invite(address, _ws.name, inviter_email, role.value, token)  # never raises
        return invite, token

    async def accept(self, user_id: str, token: str, *, email: str | None = None) -> Membership:
        """``email`` is the accepting account's own verified address: the members list shows who
        actually joined, even when an invite link was forwarded (review F2#7)."""
        invite_id = parse_invite_token(token)
        invite = await self.store.get_invite(invite_id)
        if invite is None or not hmac.compare_digest(invite.digest, invite_digest(token)):
            raise ConflictError(_INVALID_INVITE)
        if invite.is_open(self.clock.now()) and not await self._inviter_still_may(invite):
            # Its inviter was removed or demoted after sending it (or the revocation raced it).
            await self.store.revoke_invite(invite_id)
            await self._audit("revoke_invite", user_id, invite.role, invite.workspace_id,
                              {"invite_id": invite_id, "reason": "inviter_lost_authority"})
            raise ConflictError(_INVALID_INVITE)
        seats = await self._seats(invite.workspace_id)
        members = await self.store.list_members(invite.workspace_id)
        if len(members) >= seats and invite.is_open(self.clock.now()):
            raise await self._no_free_seats(invite.workspace_id, len(members), seats)
        member = await self.store.accept_invite(
            invite_id, user_id=user_id, at=self.clock.now(), seat_limit=seats,
            email=_clean_email(email) if email else None,
        )
        await self._audit("join", user_id, member.role, member.workspace_id, {"invite_id": invite_id})
        return member

    async def revoke_invite(self, actor: str, workspace_id: str, invite_id: str) -> None:
        _ws, mine = await self._team(actor, workspace_id)
        self._require(mine.role, "invite")
        invite = await self.store.get_invite(invite_id)
        if invite is None or invite.workspace_id != workspace_id:
            raise ConflictError("no such invite")
        await self.store.revoke_invite(invite_id)
        await self._audit("revoke_invite", actor, mine.role, workspace_id, {"invite_id": invite_id})

    async def remove(self, actor: str, workspace_id: str, user_id: str) -> None:
        if actor == user_id:
            await self.leave(actor, workspace_id)
            return
        _ws, mine = await self._team(actor, workspace_id)
        target = await self.store.get_membership(workspace_id, user_id)
        if target is None:
            raise ConflictError("no such member")
        if not can(mine.role, "remove_member", target_role=target.role):
            raise AuthorizationError("your role cannot remove this member")
        if not await self.store.remove_member(workspace_id, user_id, expected=target.role):
            raise ConflictError("this member's role changed; reload and try again")
        await self._audit("remove_member", actor, mine.role, workspace_id, {"member": user_id})
        await self._revoke_invites_of(workspace_id, user_id, None, actor, mine.role)
        await self._tell_member_removed(workspace_id, user_id)

    async def leave(self, user_id: str, workspace_id: str) -> None:
        _ws, mine = await self._team(user_id, workspace_id)
        if mine.role is WorkspaceRole.OWNER:
            raise ConflictError("transfer ownership first")
        if not await self.store.remove_member(workspace_id, user_id, expected=mine.role):
            raise ConflictError("your role changed; reload and try again")
        await self._audit("leave", user_id, mine.role, workspace_id)
        await self._revoke_invites_of(workspace_id, user_id, None, user_id, mine.role)
        await self._tell_member_removed(workspace_id, user_id)

    async def change_role(self, actor: str, workspace_id: str, user_id: str, role: WorkspaceRole) -> None:
        _ws, mine = await self._team(actor, workspace_id)
        role = WorkspaceRole(role)
        target = await self.store.get_membership(workspace_id, user_id)
        if target is None:
            raise ConflictError("no such member")
        if role is WorkspaceRole.OWNER or target.role is WorkspaceRole.OWNER:
            raise ValidationError("ownership changes only by transfer")
        if not can(mine.role, "change_role", target_role=target.role):
            raise AuthorizationError("your role cannot change this member's role")
        await self.store.set_role(workspace_id, user_id, role, expected=target.role)
        await self._audit("change_role", actor, mine.role, workspace_id, {"member": user_id, "role": role.value})
        if _RANK[role] < _RANK[target.role]:
            await self._revoke_invites_of(workspace_id, user_id, role, actor, mine.role)

    async def transfer(self, actor: str, workspace_id: str, to_user: str) -> None:
        _ws, mine = await self._team(actor, workspace_id)
        self._require(mine.role, "transfer")
        if to_user == actor or await self.store.get_membership(workspace_id, to_user) is None:
            raise ConflictError("ownership can only pass to another member")
        if self.owner_changing is not None:
            # Before the transfer: a failure stops it, rather than leaving the outgoing Owner's
            # card charged for a team they no longer own (F41).
            await self.owner_changing(workspace_id)
        await self.store.transfer_ownership(workspace_id, actor, to_user)
        await self._audit("transfer", actor, mine.role, workspace_id, {"to": to_user})

    async def deletion_check(self, actor: str, workspace_id: str) -> dict:
        """What the delete confirmation must say before the Owner confirms (FR-030): whether an
        App Store / Google Play subscription will keep charging after the team is gone, and which
        store it is cancelled in. Only someone who may delete the team may ask."""
        _ws, mine = await self._team(actor, workspace_id)
        self._require(mine.role, "delete")
        store = await self.store_subscription(workspace_id) if self.store_subscription is not None else None
        return {"store_subscription_live": store is not None, "store": store}

    async def delete_team(self, actor: str, workspace_id: str, reason: str | None = None) -> str:
        """Delete a team = archive it. Nothing is erased: members, invites, knowledge and shares stay
        in place but nobody can resolve the workspace, so no request, retrieval scope or cache can reach
        them. Returns the archive id. Restoring is a separate, approved request."""
        _ws, mine = await self._team(actor, workspace_id)
        self._require(mine.role, "delete")
        # Before the archive: the billing warning about a store subscription that keeps charging must
        # still be recorded with the audit entry (D-BILL-3). Nothing is erased, so the earlier
        # ``erase_knowledge`` step no longer applies: the shared knowledge stays, unreachable.
        detail = await self.deleting(workspace_id) if self.deleting is not None else {}
        members = [m.user_id for m in await self.store.list_members(workspace_id)]
        archive_id = secrets.token_hex(12)
        now = self.clock.now()
        if not await self.store.archive_workspace(workspace_id, archive_id=archive_id, archived_by=actor,
                                                  reason=reason, at=now):
            raise NotFoundError("no such workspace")
        if self.workspace_archived is not None:
            # After the archive: the workspace is already unreachable, so a failure here (hiding its
            # shares, dropping caches) is repaired by a retry and never exposes anything.
            await self.workspace_archived(workspace_id, now)
        await self._audit("delete", actor, mine.role, workspace_id, {**detail, "archive_id": archive_id})
        for member in members:
            await self._tell_member_removed(workspace_id, member)
        return archive_id

    # -- helpers --------------------------------------------------------------------------

    async def _team(self, user_id: str, workspace_id: str) -> tuple[Workspace, Membership]:
        ws, mine = await self.resolve(user_id, workspace_id)
        if ws.kind is not WorkspaceKind.TEAM:
            raise ValidationError("a personal workspace has no members to manage")
        return ws, mine

    async def _inviter_still_may(self, invite: Invite) -> bool:
        """Whether the invite's sender is still a member who may invite to its role."""
        inviter = await self.store.get_membership(invite.workspace_id, invite.created_by)
        return (inviter is not None and can(inviter.role, "invite")
                and _RANK[WorkspaceRole(invite.role)] <= _RANK[inviter.role])

    async def _revoke_invites_of(self, workspace_id: str, user_id: str, role: WorkspaceRole | None,
                                actor: str, actor_role: WorkspaceRole) -> None:
        """Revoke ``user_id``'s open invites that ``role`` (None: no longer a member) could not
        send (F9)."""
        now = self.clock.now()
        for invite in await self.store.list_invites(workspace_id):
            if invite.created_by != user_id or not invite.is_open(now):
                continue
            if role is not None and can(role, "invite") and _RANK[WorkspaceRole(invite.role)] <= _RANK[role]:
                continue
            if await self.store.revoke_invite(invite.invite_id):
                await self._audit("revoke_invite", actor, actor_role, workspace_id,
                                  {"invite_id": invite.invite_id, "reason": "inviter_lost_authority"})

    @staticmethod
    def _require(role: WorkspaceRole, action: str) -> None:
        if not can(role, action):
            raise AuthorizationError(f"your role cannot {action.replace('_', ' ')} in this workspace")

    async def _audit(
        self, verb: str, actor: str, role: WorkspaceRole, workspace_id: str, detail: dict | None = None
    ) -> None:
        await self.audit.record(AuditEvent(
            action=f"workspace.{verb}", actor=actor, actor_role=f"workspace:{role.value}",
            resource=f"workspace:{workspace_id}", outcome="ok", at=self.clock.now(),
            detail=dict(detail or {}),
        ))


def _personal_name(display_name: str) -> str:
    try:
        return clean_workspace_name(display_name) if display_name else "Personal"
    except ValidationError:
        return "Personal"


def _clean_email(email: str) -> str:
    address = (email or "").strip().lower()
    local, _, domain = address.partition("@")
    if not local or "." not in domain or len(address) > _MAX_EMAIL or any(c.isspace() for c in address):
        raise ValidationError("a valid email address is required")
    return address
