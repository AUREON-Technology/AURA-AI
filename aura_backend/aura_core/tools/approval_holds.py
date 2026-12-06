"""Approval hold and restore for Engineer sessions (ADR-072 decision 3, WP-06).

When an Engineer turn pauses for approval, the cloud workspace behind it is **saved and its sandbox
released**, so no sandbox hours accrue while the person decides (up to 24 h). **Approve restores
it first**, then the kernel claims the confirmation and runs *exactly* the approved call (the
call-digest binding in ``execution/confirmations.py`` is untouched: a changed argument is refused
there, with or without this module).

Three promises, each with a test:

* **A failed save never destroys the workspace.** The runner leaves the sandbox running when a save
  fails; this module only records ``save_failed`` and tries again later. Nothing here deletes.
* **A lost checkpoint is a defined state.** Approve on a workspace whose saved copy is gone refuses
  with reason ``workspace_lost`` and runs nothing; it does not re-create an empty workspace, and it
  does not consume the approval (a retry says the same thing).
* **Expiry is explicit.** Past ``expires_at`` Approve says ``approval_expired``, so the person is
  offered to ask again, rather than the generic "already used".

Everything is a no-op unless ``AURA_APPROVAL_HOLD_ENABLED`` and the deployment is a per-person cloud
sandbox one: with it off the kernel behaves exactly as before.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Sequence

from ..domain.approval_holds import (
    REASON_CANCELLED,
    REASON_EXPIRED,
    REASON_LOST,
    REASON_RESTORE_FAILED,
    ApprovalHold,
    WorkspaceLostError,
)
from ..domain.errors import AuraError, ConfirmationInvalidError, DependencyUnavailableError
from ..domain.identifiers import UserId
from ..execution.approval_holds import ApprovalHoldRegistry
from ..observability.logging import get_logger

__all__ = ["ApprovalHoldCoordinator"]

logger = get_logger("approval_holds")


def _token_of(approval_ids: Sequence[str]) -> str | None:
    """The turn token inside ``apr.<token>.<nonce>``; ``None`` for anything else (the confirmation
    store refuses those itself, with its own wording)."""
    for approval_id in approval_ids:
        parts = str(approval_id).split(".")
        if len(parts) == 3 and parts[0] == "apr" and parts[1]:
            return parts[1]
    return None


class ApprovalHoldCoordinator:
    def __init__(
        self, registry: ApprovalHoldRegistry, manager: Any, *, settings: Any, clock: Callable[[], Any],
        confirmations: Any = None, sessions: Any = None,
    ) -> None:
        self._registry = registry
        self._manager = manager
        self._settings = settings
        self._clock = clock
        self._confirmations = confirmations
        #: Optional ``CloudSessionStore``: a hold moves the session's status; never required.
        self._sessions = sessions
        #: correlation id -> hold tokens made by that turn, in this process.
        self._by_turn: dict[str, list[str]] = {}
        self._background: set[asyncio.Task] = set()

    # -- policy ---------------------------------------------------------------------------------

    @property
    def active(self) -> bool:
        return bool(self._settings.enabled) and bool(getattr(self._manager, "saves_on_turn_end", False))

    def ttl_for_engineer(self) -> int | None:
        """The window for an Engineer hold, ``None`` when this module is off. Copilot never asks."""
        return int(self._settings.engineer_ttl_s) if self.active else None

    # -- a turn pauses --------------------------------------------------------------------------

    async def note_hold(
        self, *, approval_ids: Sequence[str], user_id: str, session_id: str | None,
        correlation_id: str | None, ttl_s: int,
    ) -> None:
        """Record the wait. Never raises: a hold must not depend on this courtesy."""
        try:
            token = _token_of(approval_ids)
            if token is None or not self.active:
                return
            now = self._clock()
            repos: tuple[str, ...] = ()
            if correlation_id:
                used = self._manager.turn_workspaces(correlation_id)
                if used is not None and used[0].value == user_id:
                    repos = used[1]
            hold = ApprovalHold(
                token=token, owner_id=user_id, session_id=session_id, created_at=now,
                expires_at=ApprovalHoldRegistry.expiry(now, ttl_s), approval_id=next(iter(approval_ids), None),
                repos=repos, state="pending_save" if repos else "saved", updated_at=now,
            )
            await self._registry.put(hold)
            if correlation_id:
                self._by_turn.setdefault(correlation_id, []).append(token)
            await self._mark_session(user_id, session_id, "waiting_approval")
        except Exception:
            logger.warning("could not record an approval hold", exc_info=True)

    # -- the turn ends --------------------------------------------------------------------------

    def release_in_background(self, correlation_id: str) -> bool:
        """The turn ended: if it held calls for approval, save its workspaces and release the
        sandbox, in the background. ``True`` when this module took the turn (the plain turn-end
        save must then not run too)."""
        tokens = self._by_turn.pop(correlation_id, None)
        if not tokens:
            return False
        task = asyncio.ensure_future(self.release(correlation_id, tokens))
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return True

    async def release(self, correlation_id: str, tokens: Sequence[str]) -> None:
        """Save each workspace the held turn used, retrying a failed save. Records what happened;
        deletes nothing, ever."""
        used = self._manager.turn_workspaces(correlation_id)
        report: dict[str, list[str]] = {"saved": [], "failed": []}
        if used is not None:
            user, repos = used
            pending = list(repos)
            attempts = max(1, int(self._settings.release_attempts))
            for attempt in range(attempts):
                try:
                    done = await self._manager.end_turn(user, pending)
                except Exception:
                    logger.warning("saving a held workspace failed", exc_info=True)
                    done = {"saved": [], "failed": list(pending)}
                report["saved"].extend(done.get("saved", ()))
                pending = list(done.get("failed", ()))
                if not pending:
                    break
                if attempt + 1 < attempts and self._settings.release_retry_s > 0:
                    await asyncio.sleep(float(self._settings.release_retry_s))
            report["failed"] = pending
            # The turn's bookkeeping is spent once the save was tried; the idle sweep takes over.
            self._manager.forget_turn(correlation_id)
            checkpoints = await self._manager.checkpoints_of(user, list(repos))
        else:
            checkpoints = {}
        failed = bool(report["failed"])
        for token in tokens:
            await self._registry.transition(
                token, "save_failed" if failed else "saved", allowed_from=("pending_save", "saved", "save_failed"),
                saved=checkpoints,
                detail=("workspace left running; the idle sweep will save it: " + ", ".join(report["failed"])) if failed else "",
            )

    # -- Approve --------------------------------------------------------------------------------

    async def before_resume(
        self, approval_ids: Sequence[str], *, user_id: str, session_id: str | None,
        correlation_id: str | None = None,
    ) -> None:
        """Called before the confirmation is claimed. Returns when the call may be released;
        otherwise raises, having consumed nothing.

        * no hold record, or someone else's, or already resumed -> returns (the confirmation store
          gives its own answer);
        * past ``expires_at`` -> ``approval_expired``;
        * the saved copy is gone -> ``workspace_lost`` (terminal, runs nothing);
        * the vendor cannot be reached -> ``workspace_restore_failed`` (retryable, the hold stays).
        """
        token = _token_of(approval_ids)
        if token is None:
            return
        hold = await self._registry.get(token)
        if hold is None or hold.owner_id != user_id or hold.session_id != session_id:
            return
        if hold.state == "resumed":
            return
        now = self._clock()
        if hold.state == "expired" or hold.expired_at(now):
            await self._registry.transition(token, "expired")
            await self._mark_session(user_id, session_id, "expired")
            raise ConfirmationInvalidError(
                "this approval expired; ask again and a fresh one will be issued",
                details={"reason": REASON_EXPIRED, "expired_at": hold.expires_at.isoformat()},
            )
        if hold.state == "cancelled":
            raise ConfirmationInvalidError(
                "this approval was cancelled when the session was stopped; ask again",
                details={"reason": REASON_CANCELLED},
            )
        if hold.state == "lost":
            raise self._lost(hold.detail)
        user = UserId(user_id)
        for repo in hold.repos:
            try:
                await self._manager.restore(
                    user, repo, require_saved=hold.saved.get(repo) is not None,
                    correlation_id=correlation_id,
                )
            except WorkspaceLostError as exc:
                await self._registry.transition(token, "lost", detail=str(exc))
                logger.warning("an approved call was refused: the workspace's saved copy is gone",
                               extra={"workspace": repo})
                raise self._lost(str(exc)) from None
            except AuraError:
                raise  # consent, hours, capacity: refusals with codes of their own; nothing ran
            except Exception as exc:
                logger.warning("could not restore a workspace for an approval", exc_info=True)
                raise DependencyUnavailableError(
                    "the workspace could not be restored right now; nothing ran. Try approving again",
                    dependency="cloud_sandbox",
                    details={"reason": REASON_RESTORE_FAILED, "workspace": repo},
                ) from exc
        await self._registry.transition(
            token, "restored", allowed_from=("pending_save", "saved", "save_failed", "restored"))

    @staticmethod
    def _lost(detail: str) -> ConfirmationInvalidError:
        return ConfirmationInvalidError(
            "the workspace this approval was for is gone, so nothing ran. Start the work again",
            details={"reason": REASON_LOST, **({"detail": detail} if detail else {})},
        )

    async def resumed(self, approval_ids: Sequence[str], *, user_id: str, session_id: str | None) -> None:
        token = _token_of(approval_ids)
        if token is None:
            return
        try:
            await self._registry.transition(token, "resumed")
            await self._mark_session(user_id, session_id, "running")
        except Exception:
            logger.debug("could not record a resumed hold", exc_info=True)

    # -- Stop while waiting ---------------------------------------------------------------------

    async def cancel(self, owner_id: str, session_id: str) -> bool:
        """The person stopped a session that is waiting for approval: the hold ends, the held turn is
        refused so it can never be approved later, and the workspace is left saved -- never
        deleted. ``True`` when there was a live hold."""
        hold = await self._registry.for_session(owner_id, session_id)
        if hold is None or hold.state in ("resumed", "lost", "expired", "cancelled"):
            return False
        if self._confirmations is not None and hold.approval_id:
            try:
                await self._confirmations.reject(hold.approval_id, user_id=owner_id, session_id=session_id)
            except ConfirmationInvalidError:
                pass  # already gone: nothing left to approve either way
        await self._registry.transition(hold.token, "cancelled")
        await self._mark_session(owner_id, session_id, "stopped")
        return True

    # -- the record -----------------------------------------------------------------------------

    async def _mark_session(self, owner_id: str, session_id: str | None, status: str) -> None:
        if self._sessions is None or not session_id:
            return
        try:
            await self._sessions.update(owner_id, session_id, at=self._clock(), status=status)
        except Exception:
            logger.debug("could not move a cloud session's status", exc_info=True)
