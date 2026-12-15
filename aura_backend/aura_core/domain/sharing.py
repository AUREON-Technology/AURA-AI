"""A chat a member shared with their team (SaaS P1-F1, spec §5.2). Stdlib only (ADR-001).

Team chats are private by default; sharing puts a *copy* of the member's own chat into the team
workspace, readable by every member. The copy comes from the member's app: the server's episodic
transcript is a short rolling window, not the conversation. The member's own chat rows never become
team-readable.

**A share is active** while it is not revoked and has not expired. Unsharing *revokes* it
(``revoked_at``, reason ``unshared``): it is hidden at once and its quota slot is free. Sharing the same
chat again reuses the same row if the member has capacity, clears the revocation and starts a new
:data:`SHARE_TTL`. Only active shares count toward :data:`MAX_SHARES_PER_MEMBER`. The expiry applies from
the moment a chat is (re)shared; a share made before it existed has no expiry. A share hidden because its
sharer's account was deleted or its workspace archived carries that reason, so a restoration brings back
exactly those and never a chat someone unshared on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .errors import ValidationError

__all__ = [
    "MAX_SHARED_CHARS",
    "MAX_SHARED_MESSAGES",
    "MAX_SHARES_PER_MEMBER",
    "MAX_TITLE_CHARS",
    "REVOKED_ACCOUNT_DELETED",
    "REVOKED_UNSHARED",
    "REVOKED_WORKSPACE_ARCHIVED",
    "SHARE_TTL",
    "SharedConversation",
    "SharedMessage",
    "parse_shared_messages",
]

MAX_SHARED_MESSAGES = 200
MAX_SHARED_CHARS = 200_000
MAX_TITLE_CHARS = 120
#: Distinct chats one member may have shared into one team at a time (review F1#5).
MAX_SHARES_PER_MEMBER = 50
#: How long a newly shared (or explicitly re-shared) chat stays readable. Approved default.
SHARE_TTL = timedelta(days=30)
REVOKED_UNSHARED = "unshared"
REVOKED_ACCOUNT_DELETED = "account_deleted"
REVOKED_WORKSPACE_ARCHIVED = "workspace_archived"
_ROLES = ("user", "assistant")


@dataclass(frozen=True, slots=True)
class SharedMessage:
    role: str
    text: str


@dataclass(frozen=True, slots=True)
class SharedConversation:
    id: str
    workspace_id: str
    shared_by: str
    #: The sharer's own conversation id: sharing it again replaces this copy.
    source_id: str
    title: str
    messages: tuple[SharedMessage, ...]
    created_at: datetime
    #: None = never expires (every share made before expiry existed).
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    #: Why it is hidden: unshared, account_deleted or workspace_archived. Set exactly when revoked_at is.
    revoked_reason: str | None = None

    def is_active(self, now: datetime) -> bool:
        return self.revoked_at is None and (self.expires_at is None or self.expires_at > now)


def parse_shared_messages(raw: Any) -> tuple[SharedMessage, ...]:
    if not isinstance(raw, (list, tuple)) or not raw:
        raise ValidationError("a shared chat needs at least one message")
    if len(raw) > MAX_SHARED_MESSAGES:
        raise ValidationError(f"a shared chat can hold at most {MAX_SHARED_MESSAGES} messages")
    messages, total = [], 0
    for item in raw:
        role = item.get("role") if isinstance(item, dict) else None
        text = item.get("text") if isinstance(item, dict) else None
        if role not in _ROLES or not isinstance(text, str):
            raise ValidationError("each message needs a role (user or assistant) and text")
        if "\x00" in text:
            raise ValidationError("a message cannot contain a NUL character")
        total += len(text)
        if total > MAX_SHARED_CHARS:
            raise ValidationError(f"a shared chat can hold at most {MAX_SHARED_CHARS} characters")
        messages.append(SharedMessage(role, text))
    return tuple(messages)
